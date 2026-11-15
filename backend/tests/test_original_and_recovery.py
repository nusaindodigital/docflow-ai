# Open Original + interrupted upload recovery. Needs MONGO_URL/DB_NAME of the backend under test (scratch DB only).
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests
from pymongo import MongoClient

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
FIX = Path(__file__).parent / "fixtures"
db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]


def account():
    r = requests.post(f"{API}/auth/register", json={"email": f"test_feat_{uuid.uuid4().hex[:8]}@example.com", "password": "Feature-123!", "name": "TEST Feat", "workspace_name": "TEST Feat WS"})
    s = requests.Session(); s.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return s


def upload(s, gid, name, path=None, data=None):
    return s.post(f"{API}/upload-groups/{gid}/files", files={"file": (name, data or (FIX / name).read_bytes())}, data={"relative_path": path or name})


def make_stale(gid, minutes=30):
    old = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
    db.upload_groups.update_one({"id": gid}, {"$set": {"created_at": old}})
    db.documents.update_many({"upload_group_id": gid}, {"$set": {"created_at": old}})


@pytest.fixture(scope="module")
def s():
    return account()


def test_open_original_returns_exact_bytes(s):
    g = s.post(f"{API}/upload-groups", json={"name": "TEST orig"}).json()
    doc = upload(s, g["id"], "invoice_success.pdf").json()["documents"][0]
    assert s.get(f"{API}/documents/{doc['id']}").json()["has_original"] is True
    r = s.get(f"{API}/documents/{doc['id']}/original")
    assert r.status_code == 200 and r.content == (FIX / "invoice_success.pdf").read_bytes()
    assert r.headers["content-type"].startswith("application/pdf")
    assert r.headers["content-disposition"].startswith("inline") and "invoice_success.pdf" in r.headers["content-disposition"]
    assert r.headers["x-content-type-options"] == "nosniff" and "no-store" in r.headers["cache-control"]
    assert db.audit_logs.count_documents({"action": "document.original_viewed", "document_id": doc["id"]}) == 1


def test_open_original_authorization(s):
    g = s.post(f"{API}/upload-groups", json={"name": "TEST orig auth"}).json()
    doc = upload(s, g["id"], "invoice_success.pdf").json()["documents"][0]
    assert requests.get(f"{API}/documents/{doc['id']}/original").status_code == 401
    assert requests.get(f"{API}/documents/{doc['id']}/original", headers={"Authorization": "Bearer bad"}).status_code == 401
    assert account().get(f"{API}/documents/{doc['id']}/original").status_code == 404


def test_open_original_not_stored(s):
    g = s.post(f"{API}/upload-groups", json={"name": "TEST orig none"}).json()
    doc = upload(s, g["id"], "photo.jpg").json()["documents"][0]
    assert s.get(f"{API}/documents/{doc['id']}").json()["has_original"] is False
    assert s.get(f"{API}/documents/{doc['id']}/original").status_code == 404


def test_fresh_unsealed_group_is_uploading_not_interrupted(s):
    g = s.post(f"{API}/upload-groups", json={"name": "TEST fresh"}).json()
    upload(s, g["id"], "invoice_success.pdf")
    assert s.get(f"{API}/upload-groups/{g['id']}").json()["upload_state"] == "uploading"
    assert s.post(f"{API}/upload-groups/{g['id']}/recover").status_code == 409


def test_interrupted_detect_resume_and_recover(s):
    g = s.post(f"{API}/upload-groups", json={"name": "TEST interrupted", "source": "folder"}).json()
    upload(s, g["id"], "invoice_success.pdf", "batch/a/invoice_success.pdf")
    upload(s, g["id"], "receipt_success.pdf", "batch/b/receipt_success.pdf")
    import time
    for _ in range(30):
        if all(d["status"] not in ("queued", "processing") for d in s.get(f"{API}/upload-groups/{g['id']}").json()["documents"]): break
        time.sleep(1)
    make_stale(g["id"])
    before = {d["id"]: (d["status"], d.get("processed_at")) for d in db.documents.find({"upload_group_id": g["id"]})}
    detail = s.get(f"{API}/upload-groups/{g['id']}").json()
    assert detail["upload_state"] == "interrupted"
    assert any(x["id"] == g["id"] and x["upload_state"] == "interrupted" for x in s.get(f"{API}/upload-groups").json())
    # resume: re-sending the same file is skipped, a new one is added
    again = upload(s, g["id"], "invoice_success.pdf", "batch/a/invoice_success.pdf").json()["documents"][0]
    assert again["already_uploaded"] is True
    new = upload(s, g["id"], "invoice_partial.pdf", "batch/c/invoice_partial.pdf").json()["documents"][0]
    assert not new.get("already_uploaded")
    assert db.documents.count_documents({"upload_group_id": g["id"]}) == 3
    paths = sorted(d["relative_path"] for d in db.documents.find({"upload_group_id": g["id"]}))
    assert paths == ["batch/a/invoice_success.pdf", "batch/b/receipt_success.pdf", "batch/c/invoice_partial.pdf"]
    after = {d["id"]: (d["status"], d.get("processed_at")) for d in db.documents.find({"upload_group_id": g["id"], "id": {"$in": list(before)}})}
    assert after == before  # completed documents were not processed again


def test_recover_seals_without_duplicates_or_reprocessing(s):
    g = s.post(f"{API}/upload-groups", json={"name": "TEST recover"}).json()
    upload(s, g["id"], "invoice_success.pdf")
    import time
    for _ in range(30):
        if all(d["status"] not in ("queued", "processing") for d in s.get(f"{API}/upload-groups/{g['id']}").json()["documents"]): break
        time.sleep(1)
    make_stale(g["id"])
    before = list(db.documents.find({"upload_group_id": g["id"]}, {"_id": 0}))
    r = s.post(f"{API}/upload-groups/{g['id']}/recover")
    assert r.status_code == 200
    body = r.json()
    assert body["upload_complete"] is True and body["upload_state"] == "complete" and body["recovered_at"]
    assert body["notification"]["status"] == "skipped"
    assert list(db.documents.find({"upload_group_id": g["id"]}, {"_id": 0})) == before
    assert s.post(f"{API}/upload-groups/{g['id']}/recover").status_code == 409
    assert upload(s, g["id"], "invoice_partial.pdf").status_code == 409
    assert s.get(f"{API}/upload-groups/{g['id']}/export", params={"format": "xlsx"}).status_code == 200


def test_recover_empty_and_foreign(s):
    g = s.post(f"{API}/upload-groups", json={"name": "TEST empty"}).json()
    make_stale(g["id"])
    assert s.get(f"{API}/upload-groups/{g['id']}").json()["upload_state"] == "interrupted"
    assert s.post(f"{API}/upload-groups/{g['id']}/recover").status_code == 409
    assert account().post(f"{API}/upload-groups/{g['id']}/recover").status_code == 404


def wait_processed(s, gid):
    import time
    for _ in range(30):
        if all(d["status"] not in ("queued", "processing") for d in s.get(f"{API}/upload-groups/{gid}").json()["documents"]): return
        time.sleep(1)


def test_bulk_recover_each_group_independently():
    s, other = account(), account()
    a = s.post(f"{API}/upload-groups", json={"name": "TEST bulk A", "source": "folder"}).json()
    upload(s, a["id"], "invoice_success.pdf", "x/inv.pdf"); upload(s, a["id"], "photo.jpg", "x/img/photo.jpg")
    b = s.post(f"{API}/upload-groups", json={"name": "TEST bulk B"}).json()
    upload(s, b["id"], "receipt_success.pdf")
    empty = s.post(f"{API}/upload-groups", json={"name": "TEST bulk empty"}).json()
    fresh = s.post(f"{API}/upload-groups", json={"name": "TEST bulk fresh"}).json()
    upload(s, fresh["id"], "invoice_partial.pdf")
    done = s.post(f"{API}/upload-groups", json={"name": "TEST bulk done"}).json()
    upload(s, done["id"], "invoice_success.pdf"); s.post(f"{API}/upload-groups/{done['id']}/complete")
    foreign = other.post(f"{API}/upload-groups", json={"name": "TEST bulk foreign"}).json()
    upload(other, foreign["id"], "invoice_success.pdf")
    for g in (a, b, fresh, done): wait_processed(s, g["id"])
    wait_processed(other, foreign["id"])
    for g in (a, b, empty, foreign): make_stale(g["id"])
    ids = [a["id"], b["id"], fresh["id"], done["id"], foreign["id"]]
    before = {d["id"]: d for d in db.documents.find({"upload_group_id": {"$in": ids}}, {"_id": 0})}
    files_before = db["fs.files"].count_documents({})
    r = s.post(f"{API}/upload-groups/recover-interrupted")
    assert r.status_code == 200
    body = r.json(); res = {x["id"]: x for x in body["results"]}
    assert set(res) == {a["id"], b["id"], empty["id"]}
    assert res[a["id"]]["status"] == "recovered" and res[a["id"]]["documents"] == 2
    assert res[b["id"]]["status"] == "recovered" and res[empty["id"]]["status"] == "skipped"
    assert body["summary"] == {"recovered": 2, "skipped": 1, "error": 0, "eligible": 3}
    after = {d["id"]: d for d in db.documents.find({"upload_group_id": {"$in": ids}}, {"_id": 0})}
    assert after == before and db["fs.files"].count_documents({}) == files_before
    assert sorted(d["relative_path"] for d in after.values() if d["upload_group_id"] == a["id"]) == ["x/img/photo.jpg", "x/inv.pdf"]
    states = {g["id"]: g["upload_state"] for g in s.get(f"{API}/upload-groups").json()}
    assert states[a["id"]] == states[b["id"]] == "complete" and states[empty["id"]] == "interrupted" and states[fresh["id"]] == "uploading"
    assert other.get(f"{API}/upload-groups/{foreign['id']}").json()["upload_state"] == "interrupted"
    assert db.upload_groups.find_one({"id": a["id"]})["notification"]["status"] == "skipped"
    again = s.post(f"{API}/upload-groups/recover-interrupted").json()
    assert again["summary"]["recovered"] == 0 and [x["id"] for x in again["results"]] == [empty["id"]]
    assert requests.post(f"{API}/upload-groups/recover-interrupted").status_code == 401
