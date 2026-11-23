import asyncio
import hashlib
import io
import logging
import os
import re
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Optional
from urllib.parse import quote

import bcrypt
import jwt
from bson import ObjectId
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorGridFSBucket
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from pymongo import ASCENDING, DESCENDING, IndexModel
from starlette.middleware.cors import CORSMiddleware

from extraction import ANALYSIS_VERSION, analyze_pages, failure_result, unsupported_result
from exports import CSV_FILES, build_datasets, slug, to_csv, to_json, to_xlsx, to_zip
from notifications import EmailUnavailable, group_complete_email, send_email
from upload_limits import read_upload_limited

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")
mongo_url = os.environ["MONGO_URL"]
db = AsyncIOMotorClient(mongo_url)[os.environ["DB_NAME"]]
bucket = AsyncIOMotorGridFSBucket(db)
JWT_SECRET = hashlib.sha256((mongo_url + os.environ["DB_NAME"]).encode()).hexdigest()
ACCEPTED_EXTENSIONS = {"pdf", "jpg", "jpeg", "png", "tiff", "docx", "xlsx", "csv"}
MAX_FILE_SIZE = 25 * 1024 * 1024
MAX_ZIP_MEMBERS = 200
MAX_ZIP_TOTAL = 250 * 1024 * 1024
STATUSES = ["queued", "processing", "success", "partial", "failed"]
DOC_LIST_PROJECTION = {"_id": 0, "storage_id": 0, "extracted_text": 0, "analysis.evidence": 0, "analysis.fields": 0, "analysis.line_items": 0, "analysis.exceptions": 0}
PROCESS_SLOTS = asyncio.Semaphore(4)
INTERRUPTED_AFTER_SECONDS = 15 * 60
ORIGINAL_MEDIA = {"pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "tiff": "image/tiff", "csv": "text/csv; charset=utf-8",
                  "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}

app = FastAPI(title="DocFlow AI API", version="0.2.0")
api = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=2, max_length=80)
    workspace_name: str = Field(min_length=2, max_length=80)


class LoginInput(BaseModel):
    email: EmailStr
    password: str


class GroupInput(BaseModel):
    name: str = Field(default="", max_length=120)
    source: str = Field(default="files", pattern="^(files|folder|zip|mixed)$")


class PreferencesInput(BaseModel):
    notify_group_complete: bool


class Plan(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    name: str
    monthly_documents: int
    monthly_pages: int
    storage_mb: int
    price_cents: int
    description: str


FREE_PLAN = {"id": "free", "name": "Free", "monthly_documents": 500, "monthly_pages": 2000, "storage_mb": 1024, "price_cents": 0, "description": "A focused start for exploring document intelligence."}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def month_key() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def token_for(user_id: str, workspace_id: str) -> str:
    return jwt.encode({"sub": user_id, "workspace_id": workspace_id, "exp": datetime.now(timezone.utc).timestamp() + 60 * 60 * 24 * 7}, JWT_SECRET, algorithm="HS256")


def safe_user(doc: dict) -> dict:
    return {k: v for k, v in doc.items() if k not in {"_id", "password_hash"}}


def clean_path(path: str, fallback: str) -> str:
    parts = [p for p in PurePosixPath((path or "").replace("\\", "/")).parts if p not in {"", ".", "..", "/"}]
    return "/".join(parts)[:400] or fallback


def extension_of(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def empty_counts() -> dict:
    return {**{s: 0 for s in STATUSES}, "total": 0, "pages": 0, "progress": 0, "processing_status": "empty"}


def finalize_counts(c: dict) -> dict:
    done = c["success"] + c["partial"] + c["failed"]
    c["progress"] = round(done / c["total"] * 100) if c["total"] else 0
    c["processing_status"] = "empty" if not c["total"] else "processing" if c["queued"] + c["processing"] else "completed"
    return c


async def status_counts(match: dict, by_group: bool = False) -> dict:
    key = {"g": "$upload_group_id", "s": "$status"} if by_group else {"s": "$status"}
    result: dict[str, dict] = {}
    async for r in db.documents.aggregate([{"$match": match}, {"$group": {"_id": key, "n": {"$sum": 1}, "pages": {"$sum": {"$ifNull": ["$page_count", 0]}}, "last": {"$max": "$created_at"}}}]):
        bucket_key = r["_id"].get("g") if by_group else "all"
        c = result.setdefault(bucket_key, empty_counts())
        if r["_id"]["s"] in c: c[r["_id"]["s"]] += r["n"]
        c["total"] += r["n"]; c["pages"] += r["pages"]
        c["last_upload_at"] = max(filter(None, [c.get("last_upload_at"), r.get("last")]), default=None)
    for c in result.values(): finalize_counts(c)
    return result


async def current_user(authorization: Optional[str] = Header(None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Sign in required")
    try:
        claims = jwt.decode(authorization[7:], JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired session")
    user = await db.users.find_one({"id": claims["sub"], "workspace_id": claims["workspace_id"]}, {"_id": 0, "password_hash": 0})
    if not user:
        raise HTTPException(401, "Account not found")
    return user


def upload_state(group: dict, counts: dict) -> str:
    if group.get("upload_complete"): return "complete"
    last = counts.get("last_upload_at") or group.get("created_at")
    if not last: return "interrupted"
    seen = datetime.fromisoformat(last)
    seen = seen if seen.tzinfo else seen.replace(tzinfo=timezone.utc)
    return "interrupted" if (datetime.now(timezone.utc) - seen).total_seconds() >= INTERRUPTED_AFTER_SECONDS else "uploading"


def with_state(group: dict, counts: dict) -> dict:
    return {**group, "counts": counts, "upload_state": upload_state(group, counts)}


async def get_group(group_id: str, workspace_id: str) -> dict:
    group = await db.upload_groups.find_one({"id": group_id, "workspace_id": workspace_id}, {"_id": 0})
    if not group: raise HTTPException(404, "Upload group not found")
    return group


@api.post("/auth/register")
async def register(body: Credentials):
    if await db.users.find_one({"email": body.email.lower()}, {"_id": 1}):
        raise HTTPException(409, "An account with this email already exists")
    user_id, workspace_id = str(uuid.uuid4()), str(uuid.uuid4())
    created = now_iso()
    workspace = {"id": workspace_id, "name": body.workspace_name, "owner_id": user_id, "plan_id": "free", "created_at": created}
    user = {"id": user_id, "email": body.email.lower(), "name": body.name, "workspace_id": workspace_id, "role": "owner", "password_hash": bcrypt.hashpw(body.password.encode(), bcrypt.gensalt()).decode(), "created_at": created}
    await db.workspaces.insert_one(workspace.copy())
    await db.users.insert_one(user)
    await db.audit_logs.insert_one({"id": str(uuid.uuid4()), "workspace_id": workspace_id, "actor_id": user_id, "action": "workspace.created", "created_at": created})
    return {"token": token_for(user_id, workspace_id), "user": safe_user(user), "workspace": workspace}


@api.post("/auth/login")
async def login(body: LoginInput):
    user = await db.users.find_one({"email": body.email.lower()})
    if not user or not bcrypt.checkpw(body.password.encode(), user["password_hash"].encode()):
        raise HTTPException(401, "Email or password is incorrect")
    return {"token": token_for(user["id"], user["workspace_id"]), "user": safe_user(user), "workspace": await db.workspaces.find_one({"id": user["workspace_id"]}, {"_id": 0})}


@api.get("/me")
async def me(user: dict = Depends(current_user)):
    return {"user": user, "workspace": await db.workspaces.find_one({"id": user["workspace_id"]}, {"_id": 0})}


@api.patch("/me/preferences")
async def update_preferences(body: PreferencesInput, user: dict = Depends(current_user)):
    await db.users.update_one({"id": user["id"]}, {"$set": {"notify_group_complete": body.notify_group_complete}})
    return {"notify_group_complete": body.notify_group_complete}


@api.get("/dashboard")
async def dashboard(user: dict = Depends(current_user)):
    scope = {"workspace_id": user["workspace_id"]}
    counts = (await status_counts(scope)).get("all", empty_counts())
    finished = counts["success"] + counts["partial"] + counts["failed"]
    groups = await db.upload_groups.find(scope, {"_id": 0}).sort("created_at", DESCENDING).limit(5).to_list(5)
    per_group = await status_counts({**scope, "upload_group_id": {"$in": [g["id"] for g in groups]}}, by_group=True)
    return {"metrics": {**counts, "upload_groups": await db.upload_groups.count_documents(scope), "success_rate": round(counts["success"] / finished * 100) if finished else 0},
            "recent_groups": [with_state(g, per_group.get(g["id"], empty_counts())) for g in groups]}


@api.post("/upload-groups")
async def create_group(body: GroupInput, user: dict = Depends(current_user)):
    created = now_iso()
    group = {"id": str(uuid.uuid4()), "workspace_id": user["workspace_id"], "name": body.name.strip() or f"Upload {datetime.now(timezone.utc).strftime('%d %b %Y, %H:%M')} UTC", "source": body.source, "created_by": user["id"], "created_at": created}
    await db.upload_groups.insert_one(group.copy())
    return {**group, "counts": empty_counts()}


@api.get("/upload-groups")
async def list_groups(user: dict = Depends(current_user)):
    groups = await db.upload_groups.find({"workspace_id": user["workspace_id"]}, {"_id": 0}).sort("created_at", DESCENDING).to_list(500)
    per_group = await status_counts({"workspace_id": user["workspace_id"]}, by_group=True)
    return [with_state(g, per_group.get(g["id"], empty_counts())) for g in groups]


async def group_bundle(group_id: str, workspace_id: str, full: bool = False) -> tuple[dict, dict, list[dict]]:
    group = await get_group(group_id, workspace_id)
    projection = {"_id": 0, "storage_id": 0, "extracted_text": 0} if full else DOC_LIST_PROJECTION
    docs = await db.documents.find({"workspace_id": workspace_id, "upload_group_id": group_id}, projection).sort([("relative_path", ASCENDING), ("created_at", ASCENDING)]).to_list(5000)
    counts = (await status_counts({"workspace_id": workspace_id, "upload_group_id": group_id})).get("all", empty_counts())
    return group, counts, docs


@api.get("/upload-groups/{group_id}")
async def group_detail(group_id: str, user: dict = Depends(current_user)):
    group, counts, docs = await group_bundle(group_id, user["workspace_id"])
    return {**with_state(group, counts), "documents": docs}


@api.get("/upload-groups/{group_id}/preview")
async def group_preview(group_id: str, user: dict = Depends(current_user)):
    group, counts, docs = await group_bundle(group_id, user["workspace_id"], full=True)
    return {"group": group, "counts": counts, "datasets": build_datasets(group, counts, docs)}


@api.get("/upload-groups/{group_id}/export")
async def group_export(group_id: str, format: str = "xlsx", dataset: str = "documents", supplier_summary: bool = False, user: dict = Depends(current_user)):
    group, counts, docs = await group_bundle(group_id, user["workspace_id"], full=True)
    if counts["processing_status"] == "processing": raise HTTPException(409, "This upload group is still processing. Export when every document has finished.")
    if not counts["total"]: raise HTTPException(409, "This upload group has no documents to export.")
    stem = slug(group["name"])
    if format == "json":
        body, media, name = to_json(group, counts, docs), "application/json", f"{stem}.json"
    else:
        data = build_datasets(group, counts, docs, supplier_summary)
        if format == "xlsx": body, media, name = to_xlsx(data), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{stem}.xlsx"
        elif format == "csv":
            if dataset not in CSV_FILES: raise HTTPException(400, "Unknown CSV dataset")
            body, media, name = to_csv(data[dataset]), "text/csv; charset=utf-8", f"{stem}-{CSV_FILES[dataset]}"
        elif format == "zip": body, media, name = to_zip(group, counts, docs, data), "application/zip", f"{stem}-export.zip"
        else: raise HTTPException(400, "Unknown export format")
    await db.audit_logs.insert_one({"id": str(uuid.uuid4()), "workspace_id": user["workspace_id"], "actor_id": user["id"], "action": f"export.{format}", "upload_group_id": group_id, "created_at": now_iso()})
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


async def reserve_quota(workspace_id: str) -> bool:
    workspace = await db.workspaces.find_one({"id": workspace_id}, {"_id": 0})
    plan = await db.plans.find_one({"id": workspace.get("plan_id", "free")}, {"_id": 0}) or FREE_PLAN
    scope = {"workspace_id": workspace_id, "month": month_key()}
    await db.usage.update_one(scope, {"$setOnInsert": {"documents": 0, "pages": 0, "storage_bytes": 0}}, upsert=True)
    result = await db.usage.update_one({**scope, "documents": {"$lt": plan["monthly_documents"]}}, {"$inc": {"documents": 1}})
    return result.modified_count == 1


async def create_document(user: dict, group: dict, name: str, relative_path: str, content: Optional[bytes], size: int, failure: Optional[dict] = None) -> dict:
    existing = await db.documents.find_one({"workspace_id": user["workspace_id"], "upload_group_id": group["id"], "relative_path": relative_path, "original_name": name, "size_bytes": size}, {"_id": 0, "storage_id": 0, "extracted_text": 0})
    if existing: return {**existing, "already_uploaded": True}
    extension = extension_of(name)
    if failure is None and extension != "pdf": failure = unsupported_result(extension)
    if failure is None and not await reserve_quota(user["workspace_id"]):
        failure = failure_result("Your monthly document quota has been reached, so this file was not processed.", "Wait for next month's allowance or ask an administrator to raise the plan limit.", "quota_reached")
    storage_id = str(await bucket.upload_from_stream(name, content)) if failure is None and content else None
    created = now_iso()
    doc = {"id": str(uuid.uuid4()), "workspace_id": user["workspace_id"], "upload_group_id": group["id"], "uploaded_by": user["id"], "original_name": name, "relative_path": relative_path, "file_type": extension, "size_bytes": size, "storage_id": storage_id,
           "status": failure["status"] if failure else "queued", "progress": 100 if failure else 5, "page_count": 0, "extracted_text": "", "analysis": failure or {}, "analysis_version": ANALYSIS_VERSION, "created_at": created, "updated_at": created}
    await db.documents.insert_one(doc.copy())
    if storage_id:
        await db.usage.update_one({"workspace_id": user["workspace_id"], "month": month_key()}, {"$inc": {"storage_bytes": size}})
        asyncio.create_task(process_document(doc["id"]))
    return {k: v for k, v in doc.items() if k not in {"storage_id", "extracted_text"}}


async def ingest_zip(user: dict, group: dict, zip_name: str, zip_path: str, content: bytes) -> list[dict]:
    def fail(reason, action):
        return create_document(user, group, zip_name, zip_path, None, len(content), failure_result(reason, action, "zip_error"))
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile:
        return [await fail("The ZIP archive is damaged or not a valid ZIP file.", "Re-create the ZIP archive and upload it again.")]
    members = [m for m in archive.infolist() if not m.is_dir() and not m.filename.startswith("__MACOSX/") and not PurePosixPath(m.filename).name.startswith(".")]
    if not members: return [await fail("The ZIP archive contains no files.", "Add documents to the archive and upload it again.")]
    if len(members) > MAX_ZIP_MEMBERS or sum(m.file_size for m in members) > MAX_ZIP_TOTAL:
        return [await fail(f"The ZIP archive is too large (limit {MAX_ZIP_MEMBERS} files and 250 MB uncompressed).", "Split the archive into smaller ZIP files.")]
    created = []
    for member in members:
        name = PurePosixPath(member.filename).name
        path = clean_path(f"{zip_path}/{member.filename}", name)
        if extension_of(name) == "zip":
            created.append(await create_document(user, group, name, path, None, member.file_size, failure_result("Nested ZIP archives are not unpacked.", "Extract the inner archive and upload its files directly.", "nested_zip")))
        elif member.file_size > MAX_FILE_SIZE:
            created.append(await create_document(user, group, name, path, None, member.file_size, failure_result("The file is larger than 25 MB.", "Split or compress the document and upload it again.", "file_too_large")))
        else:
            try:
                data = archive.read(member)
            except (RuntimeError, zipfile.BadZipFile, NotImplementedError):
                created.append(await create_document(user, group, name, path, None, member.file_size, failure_result("This file inside the ZIP could not be read (it may be password-protected or damaged).", "Extract it manually and upload it directly.", "zip_member_unreadable")))
                continue
            created.append(await create_document(user, group, name, path, data, len(data)))
    return created


@api.post("/upload-groups/{group_id}/files")
async def upload_file(group_id: str, file: UploadFile = File(...), relative_path: str = Form(""), user: dict = Depends(current_user)):
    group = await get_group(group_id, user["workspace_id"])
    if group.get("upload_complete"): raise HTTPException(409, "This upload group is closed. Start a new upload to add more files.")
    name = PurePosixPath((file.filename or "document").replace("\\", "/")).name or "document"
    path = clean_path(relative_path, name)
    content, size, too_large = await read_upload_limited(file, MAX_FILE_SIZE)
    extension = extension_of(name)
    if not content:
        docs = [await create_document(user, group, name, path, None, 0, failure_result("The file is empty.", "Check the original file and upload it again.", "empty_file"))]
    elif too_large:
        docs = [await create_document(user, group, name, path, None, size, failure_result("The file is larger than 25 MB.", "Split or compress the document and upload it again.", "file_too_large"))]
    elif extension == "zip":
        docs = await ingest_zip(user, group, name, path, content)
    else:
        docs = [await create_document(user, group, name, path, content, size)]
    await db.audit_logs.insert_one({"id": str(uuid.uuid4()), "workspace_id": user["workspace_id"], "actor_id": user["id"], "action": "document.uploaded", "upload_group_id": group_id, "file": path, "documents": len(docs), "created_at": now_iso()})
    return {"documents": docs}


@api.post("/upload-groups/{group_id}/complete")
async def complete_upload(group_id: str, user: dict = Depends(current_user)):
    await get_group(group_id, user["workspace_id"])
    if not await db.documents.count_documents({"workspace_id": user["workspace_id"], "upload_group_id": group_id}, limit=1):
        raise HTTPException(409, "Add at least one file before finishing this upload group.")
    await db.upload_groups.update_one({"id": group_id, "workspace_id": user["workspace_id"], "upload_complete": {"$ne": True}}, {"$set": {"upload_complete": True, "upload_completed_at": now_iso()}})
    await notify_if_finished(group_id)
    return await db.upload_groups.find_one({"id": group_id}, {"_id": 0})


async def seal_interrupted(group: dict, counts: dict, user: dict) -> tuple[str, str]:
    if upload_state(group, counts) != "interrupted": return "skipped", "Not interrupted (already finished or still uploading)."
    if not counts["total"]: return "skipped", "No files arrived, so there is nothing to finish. Add files to it first."
    stamp = now_iso()
    note = {"status": "skipped", "reason": "This upload was interrupted and finished later, so no completion email was sent.", "updated_at": stamp}
    sealed = await db.upload_groups.update_one({"id": group["id"], "workspace_id": user["workspace_id"], "upload_complete": {"$ne": True}},
                                               {"$set": {"upload_complete": True, "upload_completed_at": stamp, "recovered_at": stamp, "recovered_by": user["id"], "notification": group.get("notification") or note}})
    if not sealed.modified_count: return "skipped", "Already finished."
    await db.audit_logs.insert_one({"id": str(uuid.uuid4()), "workspace_id": user["workspace_id"], "actor_id": user["id"], "action": "upload_group.recovered", "upload_group_id": group["id"], "documents": counts["total"], "created_at": stamp})
    return "recovered", f"Finished with {counts['total']} document(s); nothing was reprocessed."


@api.post("/upload-groups/recover-interrupted")
async def recover_all_interrupted(user: dict = Depends(current_user)):
    groups = await db.upload_groups.find({"workspace_id": user["workspace_id"], "upload_complete": {"$ne": True}}, {"_id": 0}).sort("created_at", DESCENDING).to_list(1000)
    per_group = await status_counts({"workspace_id": user["workspace_id"], "upload_group_id": {"$in": [g["id"] for g in groups]}}, by_group=True)
    results = []
    for group in groups:
        counts = per_group.get(group["id"], empty_counts())
        if upload_state(group, counts) != "interrupted": continue
        try:
            status, message = await seal_interrupted(group, counts, user)
        except Exception:
            logger.exception("bulk recovery failed: %s", group["id"])
            status, message = "error", "Could not be finished right now. Nothing was changed; try again."
        results.append({"id": group["id"], "name": group["name"], "documents": counts["total"], "status": status, "message": message})
    summary = {k: sum(r["status"] == k for r in results) for k in ("recovered", "skipped", "error")}
    return {"results": results, "summary": {**summary, "eligible": len(results)}}


@api.post("/upload-groups/{group_id}/recover")
async def recover_upload(group_id: str, user: dict = Depends(current_user)):
    group = await get_group(group_id, user["workspace_id"])
    counts = (await status_counts({"workspace_id": user["workspace_id"], "upload_group_id": group_id})).get("all", empty_counts())
    status, message = await seal_interrupted(group, counts, user)
    if status != "recovered": raise HTTPException(409, message)
    group, counts, docs = await group_bundle(group_id, user["workspace_id"])
    return {**with_state(group, counts), "documents": docs}


async def notify_if_finished(group_id: str):
    try:
        group = await db.upload_groups.find_one({"id": group_id, "upload_complete": True, "notification": {"$exists": False}}, {"_id": 0})
        if not group: return
        counts = (await status_counts({"workspace_id": group["workspace_id"], "upload_group_id": group_id})).get("all", empty_counts())
        if counts["processing_status"] != "completed": return
        claimed = await db.upload_groups.update_one({"id": group_id, "notification": {"$exists": False}}, {"$set": {"notification": {"status": "sending", "updated_at": now_iso()}}})
        if not claimed.modified_count: return
        user = await db.users.find_one({"id": group.get("created_by"), "workspace_id": group["workspace_id"]}, {"_id": 0, "password_hash": 0})
        if not user or user.get("notify_group_complete", True) is False:
            note = {"status": "skipped", "reason": "Notifications are turned off for this user"}
        else:
            try:
                subject, html = group_complete_email(user, group, counts)
                note = {"status": "sent", "email_id": await send_email(to=user["email"], subject=subject, html=html), "recipient": user["email"]}
            except (EmailUnavailable, ValueError) as err:
                note = {"status": "failed", "reason": str(err), "recipient": user["email"]}
            except Exception:
                logger.exception("completion email error: %s", group_id)
                note = {"status": "failed", "reason": "Unexpected email error", "recipient": user["email"]}
        await db.upload_groups.update_one({"id": group_id}, {"$set": {"notification": {**note, "counts": {k: counts[k] for k in ("total", "success", "partial", "failed")}, "updated_at": now_iso()}}})
    except Exception:
        logger.exception("group completion notification failed: %s", group_id)


def read_pdf_pages(data: bytes) -> list[str]:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(""):
        raise PermissionError("encrypted")
    return [(page.extract_text() or "") for page in reader.pages]


async def process_document(document_id: str):
    async with PROCESS_SLOTS:
        doc = await db.documents.find_one({"id": document_id}, {"_id": 0})
        if not doc or not doc.get("storage_id"): return
        await db.documents.update_one({"id": document_id}, {"$set": {"status": "processing", "progress": 40, "updated_at": now_iso()}})
        pages: list[str] = []
        try:
            stream = io.BytesIO()
            await bucket.download_to_stream(ObjectId(doc["storage_id"]), stream)
            pages = await asyncio.to_thread(read_pdf_pages, stream.getvalue())
            result = analyze_pages(pages)
        except PermissionError:
            result = failure_result("The PDF is password-protected.", "Remove the password from the PDF and upload it again.", "pdf_encrypted")
        except Exception:
            logger.exception("document processing failed: %s", document_id)
            result = failure_result("The PDF could not be opened; it may be damaged or not a real PDF.", "Re-export the PDF from its original source and upload it again.", "pdf_unreadable")
        page_delta = len(pages) - doc.get("page_count", 0)
        await db.documents.update_one({"id": document_id}, {"$set": {"status": result["status"], "progress": 100, "page_count": len(pages), "extracted_text": "\n\n".join(pages).strip(), "analysis": result, "analysis_version": ANALYSIS_VERSION, "processed_at": now_iso(), "updated_at": now_iso()}})
        if page_delta: await db.usage.update_one({"workspace_id": doc["workspace_id"], "month": month_key()}, {"$inc": {"pages": page_delta}}, upsert=True)
    await notify_if_finished(doc["upload_group_id"])


@api.get("/documents")
async def documents(search: str = "", status: str = "all", group_id: Optional[str] = None, user: dict = Depends(current_user)):
    query: dict[str, Any] = {"workspace_id": user["workspace_id"]}
    if search: query["original_name"] = {"$regex": re.escape(search), "$options": "i"}
    if status != "all": query["status"] = status
    if group_id: query["upload_group_id"] = group_id
    docs = await db.documents.find(query, DOC_LIST_PROJECTION).sort("created_at", DESCENDING).limit(500).to_list(500)
    names = {g["id"]: g["name"] async for g in db.upload_groups.find({"workspace_id": user["workspace_id"]}, {"_id": 0, "id": 1, "name": 1})}
    return [{**d, "upload_group_name": names.get(d.get("upload_group_id"))} for d in docs]


@api.get("/documents/{document_id}")
async def document(document_id: str, user: dict = Depends(current_user)):
    doc = await db.documents.find_one({"id": document_id, "workspace_id": user["workspace_id"]}, {"_id": 0, "storage_id": 0})
    if not doc: raise HTTPException(404, "Document not found")
    group = await db.upload_groups.find_one({"id": doc.get("upload_group_id"), "workspace_id": user["workspace_id"]}, {"_id": 0, "name": 1})
    has_original = bool(await db.documents.count_documents({"id": document_id, "workspace_id": user["workspace_id"], "storage_id": {"$nin": [None, ""]}}, limit=1))
    return {**doc, "upload_group_name": (group or {}).get("name"), "has_original": has_original}


@api.get("/documents/{document_id}/original")
async def document_original(document_id: str, user: dict = Depends(current_user)):
    doc = await db.documents.find_one({"id": document_id, "workspace_id": user["workspace_id"]}, {"_id": 0, "storage_id": 1, "original_name": 1, "file_type": 1})
    if not doc: raise HTTPException(404, "Document not found")
    if not doc.get("storage_id"): raise HTTPException(404, "The original file was not stored for this document.")
    stream = io.BytesIO()
    try:
        await bucket.download_to_stream(ObjectId(doc["storage_id"]), stream)
    except Exception:
        logger.exception("original file missing: %s", document_id)
        raise HTTPException(404, "The original file could not be found in storage.")
    await db.audit_logs.insert_one({"id": str(uuid.uuid4()), "workspace_id": user["workspace_id"], "actor_id": user["id"], "action": "document.original_viewed", "document_id": document_id, "created_at": now_iso()})
    ascii_name = re.sub(r'[^A-Za-z0-9._ -]', "_", doc["original_name"]) or "document"
    disposition = f"inline; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(doc['original_name'])}"
    return Response(stream.getvalue(), media_type=ORIGINAL_MEDIA.get(doc.get("file_type"), "application/octet-stream"),
                    headers={"Content-Disposition": disposition, "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"})


@api.post("/documents/{document_id}/retry")
async def retry(document_id: str, user: dict = Depends(current_user)):
    doc = await db.documents.find_one({"id": document_id, "workspace_id": user["workspace_id"]}, {"_id": 0, "storage_id": 1, "status": 1})
    if not doc: raise HTTPException(404, "Document not found")
    if not doc.get("storage_id"): raise HTTPException(400, "This file was not stored because it cannot be processed. Upload a supported PDF instead.")
    if doc["status"] in {"queued", "processing"}: raise HTTPException(409, "This document is already being processed")
    await db.documents.update_one({"id": document_id}, {"$set": {"status": "queued", "progress": 5, "updated_at": now_iso()}})
    asyncio.create_task(process_document(document_id))
    return {"status": "queued", "id": document_id}


@api.get("/plans", response_model=list[Plan])
async def plans():
    return await db.plans.find({}, {"_id": 0}).to_list(20) or [FREE_PLAN]


@api.get("/usage")
async def usage(user: dict = Depends(current_user)):
    workspace = await db.workspaces.find_one({"id": user["workspace_id"]}, {"_id": 0})
    plan = await db.plans.find_one({"id": workspace.get("plan_id", "free")}, {"_id": 0}) or FREE_PLAN
    current = await db.usage.find_one({"workspace_id": user["workspace_id"], "month": month_key()}, {"_id": 0}) or {"documents": 0, "pages": 0, "storage_bytes": 0}
    return {"plan": plan, "current": current}


@api.get("/health")
async def health():
    return {"status": "ok", "service": "docflow-api"}


app.include_router(api)
app.add_middleware(CORSMiddleware, allow_credentials=True, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","), allow_methods=["*"], allow_headers=["*"])


async def migrate_legacy_documents():
    legacy = db.documents.find({"upload_group_id": {"$exists": False}}, {"_id": 0, "id": 1, "workspace_id": 1, "upload_batch_id": 1, "uploaded_by": 1, "created_at": 1})
    async for doc in legacy:
        group_id = doc.get("upload_batch_id") or str(uuid.uuid4())
        await db.upload_groups.update_one({"id": group_id}, {"$setOnInsert": {"id": group_id, "workspace_id": doc["workspace_id"], "name": f"Earlier upload {doc['created_at'][:10]}", "source": "files", "created_by": doc.get("uploaded_by"), "created_at": doc["created_at"]}}, upsert=True)
        await db.documents.update_one({"id": doc["id"]}, {"$set": {"upload_group_id": group_id, "relative_path": None}, "$unset": {"fields": "", "evidence": "", "structured_data": "", "error": "", "pages": ""}})
    async for doc in db.documents.find({"$or": [{"analysis_version": {"$ne": ANALYSIS_VERSION}}, {"status": {"$in": ["queued", "processing"]}}]}, {"_id": 0, "id": 1, "file_type": 1, "storage_id": 1, "original_name": 1}):
        if doc.get("storage_id") and doc.get("file_type") == "pdf":
            await db.documents.update_one({"id": doc["id"]}, {"$set": {"status": "queued", "progress": 5}})
            asyncio.create_task(process_document(doc["id"]))
        else:
            await db.documents.update_one({"id": doc["id"]}, {"$set": {"status": "failed", "progress": 100, "analysis": unsupported_result(doc.get("file_type", "")), "analysis_version": ANALYSIS_VERSION, "relative_path": doc.get("relative_path") or doc["original_name"]}})


async def migrate_ocr_codes():
    async for doc in db.documents.find({"analysis.exceptions.exception_type": {"$in": ["no_text_layer", "ocr_not_connected"]}}, {"_id": 0, "id": 1, "file_type": 1, "storage_id": 1}):
        if doc.get("storage_id") and doc.get("file_type") == "pdf":
            await db.documents.update_one({"id": doc["id"]}, {"$set": {"status": "queued", "progress": 5}})
            asyncio.create_task(process_document(doc["id"]))
        else:
            await db.documents.update_one({"id": doc["id"]}, {"$set": {"analysis": unsupported_result(doc.get("file_type", ""))}})


@app.on_event("startup")
async def startup():
    await db.users.create_index("email", unique=True)
    await db.documents.create_indexes([IndexModel([("workspace_id", ASCENDING), ("created_at", DESCENDING)]), IndexModel([("workspace_id", ASCENDING), ("upload_group_id", ASCENDING), ("status", ASCENDING)]), IndexModel([("id", ASCENDING)], unique=True)])
    await db.upload_groups.create_indexes([IndexModel([("workspace_id", ASCENDING), ("created_at", DESCENDING)]), IndexModel([("id", ASCENDING)], unique=True)])
    await db.audit_logs.create_index([("workspace_id", ASCENDING), ("created_at", DESCENDING)])
    await db.plans.update_one({"id": "free"}, {"$set": FREE_PLAN}, upsert=True)
    await db.usage.create_index([("workspace_id", ASCENDING), ("month", ASCENDING)], unique=True)
    await migrate_legacy_documents()
    await migrate_ocr_codes()
