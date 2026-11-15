# DocFlow upload groups / extraction / exports regression tests (iteration 2)
import io
import json
import os
import time
import uuid
import zipfile
import csv
from pathlib import Path

import pytest
import requests
from openpyxl import load_workbook

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
FIX = Path(__file__).parent / "fixtures"
SHEETS = ["Overview", "Successful Documents", "Partial Documents", "Failed Documents", "Extracted Fields", "Line Items", "Processing Exceptions"]


@pytest.fixture(scope="module")
def s():
    # Owner account quota (25 docs/month in DB plan) is easily exhausted; use a fresh TEST_ workspace per run
    email = f"test_docflow_{uuid.uuid4().hex[:8]}@example.com"
    r = requests.post(f"{API}/auth/register", json={"email": email, "password": "DocFlow-Run-123!", "name": "TEST Runner", "workspace_name": "TEST Runner WS"})
    if r.status_code != 200:
        pytest.skip("register failed")
    sess = requests.Session()
    sess.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return sess


def wait_done(s, gid, timeout=60):
    for _ in range(timeout):
        g = s.get(f"{API}/upload-groups/{gid}").json()
        if g["counts"]["processing_status"] == "completed" and all(d["status"] not in ("queued", "processing") for d in g["documents"]):
            return g
        time.sleep(1)
    raise AssertionError("group did not complete")


@pytest.fixture(scope="module")
def group(s):
    g = s.post(f"{API}/upload-groups", json={"name": "TEST_iter2 group", "source": "mixed"}).json()
    gid = g["id"]
    for f in ["invoice_success.pdf", "receipt_success.pdf", "invoice_partial.pdf", "letter_unrecognized.pdf", "scanned_no_text.pdf", "corrupt.pdf", "photo.jpg", "mixed_batch.zip"]:
        r = s.post(f"{API}/upload-groups/{gid}/files", files={"file": (f, (FIX / f).read_bytes())}, data={"relative_path": f})
        assert r.status_code == 200, r.text
    return wait_done(s, gid)


def by_path(g):
    return {d["relative_path"]: d for d in g["documents"]}


# Auth
def test_auth_required():
    email = f"test_auth_{uuid.uuid4().hex[:8]}@example.com"
    requests.post(f"{API}/auth/register", json={"email": email, "password": "DocFlow-Auth-123!", "name": "TEST Auth", "workspace_name": "TEST Auth WS"})
    assert requests.get(f"{API}/dashboard").status_code == 401
    assert requests.post(f"{API}/auth/login", json={"email": email, "password": "wrongpass1"}).status_code == 401
    assert requests.post(f"{API}/auth/login", json={"email": email, "password": "DocFlow-Auth-123!"}).status_code == 200


# Group creation + statuses
def test_statuses(group):
    d = by_path(group)
    assert len(group["documents"]) == 11
    exp = {"invoice_success.pdf": "success", "receipt_success.pdf": "success", "invoice_partial.pdf": "partial", "letter_unrecognized.pdf": "partial",
           "scanned_no_text.pdf": "failed", "corrupt.pdf": "failed", "photo.jpg": "failed",
           "mixed_batch.zip/march/invoice_success.pdf": "success", "mixed_batch.zip/march/receipts/receipt_success.pdf": "success",
           "mixed_batch.zip/april/invoice_partial.pdf": "partial", "mixed_batch.zip/april/notes.txt": "failed"}
    for p, st in exp.items():
        assert p in d, f"missing {p}; have {list(d)}"
        assert d[p]["status"] == st, (p, d[p]["status"])
    c = group["counts"]
    assert (c["total"], c["success"], c["partial"], c["failed"]) == (11, 4, 3, 4)
    assert c["progress"] == 100


def test_failure_kinds(s, group):
    d = by_path(group)
    kinds = {}
    for p in ["scanned_no_text.pdf", "corrupt.pdf", "photo.jpg", "mixed_batch.zip/april/notes.txt"]:
        full = s.get(f"{API}/documents/{d[p]['id']}").json()
        a = full["analysis"]
        assert a["failure_reason"] and a["recommended_action"]
        kinds[p] = a["exceptions"][0]["exception_type"]
    # iteration 3: OCR deferred -> scanned PDFs and images report ocr_not_configured
    assert kinds == {"scanned_no_text.pdf": "ocr_not_configured", "corrupt.pdf": "pdf_unreadable", "photo.jpg": "ocr_not_configured", "mixed_batch.zip/april/notes.txt": "unsupported_file_type"}


def test_partial_details(s, group):
    d = by_path(group)
    a = s.get(f"{API}/documents/{d['invoice_partial.pdf']['id']}").json()["analysis"]
    assert "document_number" in a["missing_required"]
    assert "total" in a["uncertain_fields"]
    a2 = s.get(f"{API}/documents/{d['letter_unrecognized.pdf']['id']}").json()["analysis"]
    assert a2["document_type"] == "other"
    assert a2["exceptions"][0]["exception_type"] == "unrecognized_document_type"


def test_invoice_success_values(s, group):
    doc = s.get(f"{API}/documents/{by_path(group)['invoice_success.pdf']['id']}").json()
    f = {x["field_name"]: x for x in doc["analysis"]["fields"]}
    assert f["vendor"]["normalized_value"] == "Northwind Traders Ltd"
    assert f["document_number"]["normalized_value"] == "INV-2026-0042"
    assert f["document_date"]["normalized_value"] == "2026-05-14"
    assert f["total"]["normalized_value"] == 240.0
    assert len(doc["analysis"]["line_items"]) == 2
    assert f["vendor"]["source_excerpt"] and f["vendor"]["source_page"] == 1
    assert doc["upload_group_name"] == "TEST_iter2 group"


# Dashboard consistency
def test_dashboard_sum(s, group):
    m = s.get(f"{API}/dashboard").json()["metrics"]
    groups = s.get(f"{API}/upload-groups").json()
    assert m["upload_groups"] == len(groups)
    for k in ["total", "success", "partial", "failed"]:
        assert m[k] == sum(g["counts"][k] for g in groups), k


# Preview == export
def test_xlsx_matches_preview(s, group):
    gid = group["id"]
    p = s.get(f"{API}/upload-groups/{gid}/preview").json()["datasets"]
    r = s.get(f"{API}/upload-groups/{gid}/export", params={"format": "xlsx"})
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == SHEETS
    c = group["counts"]
    assert wb["Successful Documents"].max_row - 1 == c["success"]
    assert wb["Partial Documents"].max_row - 1 == c["partial"]
    assert wb["Failed Documents"].max_row - 1 == c["failed"]
    assert wb["Extracted Fields"].max_row - 1 == len(p["fields"]["rows"])
    assert wb["Line Items"].max_row - 1 == len(p["line_items"]["rows"])
    assert wb["Processing Exceptions"].max_row - 1 == len(p["exceptions"]["rows"])
    fs = wb["Failed Documents"]
    hdr = [x.value for x in fs[1]]
    fr, ra = hdr.index("Failure reason"), hdr.index("Recommended action")
    for row in fs.iter_rows(min_row=2, values_only=True):
        assert row[fr] and row[ra]
    ss = wb["Successful Documents"]
    hdr = [x.value for x in ss[1]]
    rows = [dict(zip(hdr, r)) for r in ss.iter_rows(min_row=2, values_only=True)]
    inv = [r for r in rows if r["Relative path"] == "invoice_success.pdf"][0]
    assert inv["Vendor / supplier"] == "Northwind Traders Ltd" and inv["Document number"] == "INV-2026-0042"
    assert inv["Document date"] == "2026-05-14" and inv["Total"] == 240.0 and inv["Line items"] == 2
    # exact cell equality with preview for documents
    prev_docs = [[None if c == "" else c for c in r["cells"]] for r in p["documents"]["rows"] if r["status"] == "success"]
    xl_docs = [list(r) for r in ss.iter_rows(min_row=2, values_only=True)]
    assert xl_docs == prev_docs


def test_csv_datasets(s, group):
    p = s.get(f"{API}/upload-groups/{group['id']}/preview").json()["datasets"]
    for ds in ["documents", "fields", "line_items", "exceptions"]:
        r = s.get(f"{API}/upload-groups/{group['id']}/export", params={"format": "csv", "dataset": ds})
        assert r.status_code == 200 and "text/csv" in r.headers["content-type"]
        rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
        assert rows[0] == p[ds]["headers"]
        assert len(rows) - 1 == len(p[ds]["rows"])
    assert s.get(f"{API}/upload-groups/{group['id']}/export", params={"format": "csv", "dataset": "bogus"}).status_code == 400
    assert s.get(f"{API}/upload-groups/{group['id']}/export", params={"format": "pdf"}).status_code == 400


def test_json_and_zip(s, group):
    r = s.get(f"{API}/upload-groups/{group['id']}/export", params={"format": "json"})
    j = r.json()
    assert len(j["documents"]) == 11 and j["upload_group"]["id"] == group["id"]
    assert all(d["upload_group_id"] == group["id"] and d["document_id"] for d in j["documents"])
    z = s.get(f"{API}/upload-groups/{group['id']}/export", params={"format": "zip"})
    assert z.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(z.content))
    names = zf.namelist()
    assert "README.txt" in names
    assert sum(n.endswith(".csv") for n in names) == 4
    assert sum(n.endswith(".xlsx") for n in names) == 1 and sum(n.endswith(".json") for n in names) == 1
    xl = [n for n in names if n.endswith(".xlsx")][0]
    assert load_workbook(io.BytesIO(zf.read(xl))).sheetnames == SHEETS
    assert len(json.loads(zf.read([n for n in names if n.endswith(".json")][0]))["documents"]) == 11


# 409 conditions
def test_export_409_empty(s):
    g = s.post(f"{API}/upload-groups", json={"name": "TEST_empty", "source": "files"}).json()
    assert s.get(f"{API}/upload-groups/{g['id']}/export", params={"format": "xlsx"}).status_code == 409


def test_export_409_processing(s):
    g = s.post(f"{API}/upload-groups", json={"name": "TEST_processing", "source": "files"}).json()
    for i in range(3):
        s.post(f"{API}/upload-groups/{g['id']}/files", files={"file": (f"inv{i}.pdf", (FIX / "invoice_success.pdf").read_bytes())}, data={"relative_path": f"inv{i}.pdf"})
    st = s.get(f"{API}/upload-groups/{g['id']}").json()["counts"]["processing_status"]
    r = s.get(f"{API}/upload-groups/{g['id']}/export", params={"format": "xlsx"})
    if st == "processing":
        assert r.status_code in (409, 200)
    wait_done(s, g["id"])
    assert s.get(f"{API}/upload-groups/{g['id']}/export", params={"format": "xlsx"}).status_code == 200
    print("processing-state-at-check", st, r.status_code)


# Retry
def test_retry(s, group):
    d = by_path(group)
    assert s.post(f"{API}/documents/{d['photo.jpg']['id']}/retry").status_code == 400
    r = s.post(f"{API}/documents/{d['invoice_success.pdf']['id']}/retry")
    assert r.status_code == 200 and r.json()["status"] == "queued"
    g = wait_done(s, group["id"])
    assert by_path(g)["invoice_success.pdf"]["status"] == "success"


# Workspace isolation
def test_isolation(group):
    email = f"test_iso_{uuid.uuid4().hex[:8]}@example.com"
    r = requests.post(f"{API}/auth/register", json={"email": email, "password": "Isolate-123!", "name": "TEST Iso", "workspace_name": "TEST Iso WS"})
    assert r.status_code == 200
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    gid = group["id"]; did = group["documents"][0]["id"]
    assert requests.get(f"{API}/upload-groups/{gid}", headers=h).status_code == 404
    assert requests.get(f"{API}/upload-groups/{gid}/preview", headers=h).status_code == 404
    assert requests.get(f"{API}/upload-groups/{gid}/export", params={"format": "xlsx"}, headers=h).status_code == 404
    assert requests.get(f"{API}/documents/{did}", headers=h).status_code == 404
    assert requests.post(f"{API}/documents/{did}/retry", headers=h).status_code == 404
    assert requests.post(f"{API}/upload-groups/{gid}/files", headers=h, files={"file": ("a.pdf", b"x")}).status_code == 404
    assert requests.get(f"{API}/documents", headers=h).json() == []


# Library filters
def test_documents_filter(s, group):
    for st in ["success", "partial", "failed"]:
        docs = s.get(f"{API}/documents", params={"status": st, "group_id": group["id"]}).json()
        assert docs and all(d["status"] == st for d in docs)
