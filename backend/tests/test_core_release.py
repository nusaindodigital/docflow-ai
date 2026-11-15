# DocFlow Core Release (iteration 3): supplier summary, upload completion/sealing, email notifications, preferences, OCR codes
import csv
import io
import os
import time
import uuid
import zipfile
from pathlib import Path

import pytest
import requests
from openpyxl import load_workbook

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
FIX = Path(__file__).parent / "fixtures"
SHEETS7 = ["Overview", "Successful Documents", "Partial Documents", "Failed Documents", "Extracted Fields", "Line Items", "Processing Exceptions"]
SHEETS8 = ["Overview", "Successful Documents", "Partial Documents", "Failed Documents", "Supplier Summary", "Extracted Fields", "Line Items", "Processing Exceptions"]


def register(email=None):
    email = email or f"test_core_{uuid.uuid4().hex[:8]}@example.com"
    r = requests.post(f"{API}/auth/register", json={"email": email, "password": "DocFlow-Core-123!", "name": "TEST Core", "workspace_name": "TEST Core WS"})
    assert r.status_code == 200, r.text
    s = requests.Session(); s.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return s, r.json()


def upload(s, gid, names):
    for f in names:
        r = s.post(f"{API}/upload-groups/{gid}/files", files={"file": (f, (FIX / f).read_bytes())}, data={"relative_path": f})
        assert r.status_code == 200, r.text


def wait_note(s, gid, timeout=60, need_note=True):
    g = None
    for _ in range(timeout):
        g = s.get(f"{API}/upload-groups/{gid}").json()
        if g["counts"]["processing_status"] == "completed" and (not need_note or (g.get("notification") and g["notification"]["status"] != "sending")):
            return g
        time.sleep(1)
    raise AssertionError(f"group not finished/notified: {g and g.get('notification')}")


@pytest.fixture(scope="module")
def acct():
    return register()


@pytest.fixture(scope="module")
def sgroup(acct):
    s, _ = acct
    g = s.post(f"{API}/upload-groups", json={"name": "TEST_supplier group", "source": "mixed"}).json()
    upload(s, g["id"], ["invoice_success.pdf", "invoice_partial.pdf", "mixed_batch.zip", "scanned_no_text.pdf"])
    r = s.post(f"{API}/upload-groups/{g['id']}/complete")
    assert r.status_code == 200 and r.json()["upload_complete"] is True
    return wait_note(s, g["id"])


def sheet_rows(ws):
    hdr = [c.value for c in ws[1]]
    return hdr, [dict(zip(hdr, r)) for r in ws.iter_rows(min_row=2, values_only=True)]


# Supplier summary sheet
def test_xlsx_without_param_has_7_sheets(acct, sgroup):
    s, _ = acct
    r = s.get(f"{API}/upload-groups/{sgroup['id']}/export", params={"format": "xlsx"})
    assert r.status_code == 200
    assert load_workbook(io.BytesIO(r.content)).sheetnames == SHEETS7
    r = s.get(f"{API}/upload-groups/{sgroup['id']}/export", params={"format": "xlsx", "supplier_summary": "false"})
    assert load_workbook(io.BytesIO(r.content)).sheetnames == SHEETS7


def test_supplier_summary_values(acct, sgroup):
    s, _ = acct
    r = s.get(f"{API}/upload-groups/{sgroup['id']}/export", params={"format": "xlsx", "supplier_summary": "true"})
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == SHEETS8
    hdr, rows = sheet_rows(wb["Supplier Summary"])
    print("SUPPLIER ROWS", rows)
    keyed = {(x["Supplier"], x["Currency"]): x for x in rows}
    nw = keyed[("Northwind Traders Ltd", "EUR")]
    assert nw["Invoices"] == 2 and nw["Total"] == 480 and nw["Total from"] == "2 of 2 invoices"
    bh = keyed[("Blue Harbor Logistics", "(Currency not stated)")]
    assert bh["Total"] is None and "Total uncertain" in bh["Notes"]
    assert bh["Uncertain amounts (excluded)"] >= 2
    assert "Currency not stated" in bh["Notes"]
    # failed docs excluded: total invoices counted == success+partial invoices only
    assert sum(x["Invoices"] for x in rows) == 4
    # overview discloses
    ov = [r[0] for r in wb["Overview"].iter_rows(values_only=True)]
    assert "Supplier Summary" in ov


def test_zip_with_supplier_summary(acct, sgroup):
    s, _ = acct
    z = zipfile.ZipFile(io.BytesIO(s.get(f"{API}/upload-groups/{sgroup['id']}/export", params={"format": "zip", "supplier_summary": "true"}).content))
    names = z.namelist()
    assert "supplier_summary.csv" in names
    xl = [n for n in names if n.endswith(".xlsx")][0]
    assert "Supplier Summary" in load_workbook(io.BytesIO(z.read(xl))).sheetnames
    rows = list(csv.reader(io.StringIO(z.read("supplier_summary.csv").decode("utf-8-sig"))))
    assert rows[0][:2] == ["Supplier", "Currency"] and len(rows) == 3
    z2 = zipfile.ZipFile(io.BytesIO(s.get(f"{API}/upload-groups/{sgroup['id']}/export", params={"format": "zip"}).content))
    assert "supplier_summary.csv" not in z2.namelist()


# Completion / sealing / notification
def test_notification_sent_once(acct, sgroup):
    _, info = acct
    n = sgroup["notification"]
    assert n["status"] == "sent", n
    assert n["email_id"] and n["recipient"] == info["user"]["email"]
    c = sgroup["counts"]
    assert n["counts"] == {k: c[k] for k in ("total", "success", "partial", "failed")}


def test_sealed_group_rejects_upload_and_complete_idempotent(acct, sgroup):
    s, _ = acct
    r = s.post(f"{API}/upload-groups/{sgroup['id']}/files", files={"file": ("x.pdf", (FIX / "invoice_success.pdf").read_bytes())})
    assert r.status_code == 409
    before = s.get(f"{API}/upload-groups/{sgroup['id']}").json()["notification"]
    r = s.post(f"{API}/upload-groups/{sgroup['id']}/complete")
    assert r.status_code == 200 and r.json()["notification"]["email_id"] == before["email_id"]


def test_retry_after_notify_no_duplicate(acct, sgroup):
    s, _ = acct
    doc = [d for d in sgroup["documents"] if d["relative_path"] == "invoice_success.pdf"][0]
    before = sgroup["notification"]
    assert s.post(f"{API}/documents/{doc['id']}/retry").status_code == 200
    g = wait_note(s, sgroup["id"])
    assert g["notification"]["email_id"] == before["email_id"] and g["notification"]["updated_at"] == before["updated_at"]


def test_unsealed_group_no_email(acct):
    s, _ = acct
    g = s.post(f"{API}/upload-groups", json={"name": "TEST_unsealed", "source": "files"}).json()
    upload(s, g["id"], ["receipt_success.pdf"])
    g2 = wait_note(s, g["id"], need_note=False)
    time.sleep(2)
    g2 = s.get(f"{API}/upload-groups/{g['id']}").json()
    assert "notification" not in g2 and not g2.get("upload_complete")


def test_complete_before_processing_done(acct):
    # complete immediately; email must be sent when last doc finishes (not before)
    s, _ = acct
    g = s.post(f"{API}/upload-groups", json={"name": "TEST_fast_complete", "source": "files"}).json()
    upload(s, g["id"], ["invoice_success.pdf", "receipt_success.pdf", "photo.jpg"])
    r = s.post(f"{API}/upload-groups/{g['id']}/complete").json()
    g2 = wait_note(s, g["id"])
    assert g2["notification"]["status"] == "sent"
    assert g2["notification"]["counts"] == {"total": 3, "success": 2, "partial": 0, "failed": 1}


def test_complete_empty_group(acct):
    s, _ = acct
    g = s.post(f"{API}/upload-groups", json={"name": "TEST_empty_complete", "source": "files"}).json()
    r = s.post(f"{API}/upload-groups/{g['id']}/complete")
    assert r.status_code == 409
    g2 = s.get(f"{API}/upload-groups/{g['id']}").json()
    assert not g2.get("upload_complete") and "notification" not in g2


# Preferences
def test_preference_off_skips_then_on(acct):
    s, _ = acct
    r = s.patch(f"{API}/me/preferences", json={"notify_group_complete": False})
    assert r.status_code == 200 and r.json() == {"notify_group_complete": False}
    assert s.get(f"{API}/me").json()["user"]["notify_group_complete"] is False
    g = s.post(f"{API}/upload-groups", json={"name": "TEST_pref_off", "source": "files"}).json()
    upload(s, g["id"], ["invoice_success.pdf", "corrupt.pdf"])
    s.post(f"{API}/upload-groups/{g['id']}/complete")
    off = wait_note(s, g["id"])
    assert off["notification"]["status"] == "skipped"
    assert (off["counts"]["success"], off["counts"]["failed"]) == (1, 1)
    assert s.patch(f"{API}/me/preferences", json={"notify_group_complete": True}).json()["notify_group_complete"] is True
    assert s.get(f"{API}/me").json()["user"]["notify_group_complete"] is True
    assert s.patch(f"{API}/me/preferences", json={}).status_code == 422
    assert requests.patch(f"{API}/me/preferences", json={"notify_group_complete": True}).status_code == 401


# Real delivery to Resend test sink
def test_real_delivery_resend_sink():
    s, info = register(f"delivered+docflow{uuid.uuid4().hex[:6]}@resend.dev")
    g = s.post(f"{API}/upload-groups", json={"name": "TEST_delivery", "source": "files"}).json()
    upload(s, g["id"], ["receipt_success.pdf"])
    s.post(f"{API}/upload-groups/{g['id']}/complete")
    g2 = wait_note(s, g["id"])
    print("delivery note", g2["notification"])
    assert g2["notification"]["status"] == "sent" and g2["notification"]["email_id"]


# OCR codes
def test_ocr_not_configured(acct):
    s, _ = acct
    g = s.post(f"{API}/upload-groups", json={"name": "TEST_ocr", "source": "files"}).json()
    upload(s, g["id"], ["scanned_no_text.pdf", "photo.jpg"])
    g2 = wait_note(s, g["id"], need_note=False)
    for d in g2["documents"]:
        full = s.get(f"{API}/documents/{d['id']}").json()
        assert full["status"] == "failed"
        assert full["analysis"]["exceptions"][0]["exception_type"] == "ocr_not_configured", (d["original_name"], full["analysis"]["exceptions"])


# Isolation for new endpoints
def test_isolation_complete_export(sgroup):
    s2, _ = register()
    gid = sgroup["id"]
    assert s2.post(f"{API}/upload-groups/{gid}/complete").status_code == 404
    assert s2.get(f"{API}/upload-groups/{gid}/export", params={"format": "xlsx", "supplier_summary": "true"}).status_code == 404
    assert s2.get(f"{API}/upload-groups/{gid}/export", params={"format": "zip", "supplier_summary": "true"}).status_code == 404
