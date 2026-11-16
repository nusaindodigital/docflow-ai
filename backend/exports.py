import csv
import io
import json
import re
import zipfile
from datetime import datetime, timezone

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from extraction import FIELD_ORDER, LABELS

DOC_HEADERS = ["Document ID", "Upload Group ID", "Upload Group", "Original filename", "Relative path", "File type", "Pages", "Document type", "Status", *[LABELS[n] for n in FIELD_ORDER], "Line items", "Missing required fields", "Uncertain fields", "Failure reason", "Recommended action", "Shipping", "Discount", "Tax components", "Tax treatment", "Detected country", "Order date", "Detected language"]
FIELD_HEADERS = ["Document ID", "Original filename", "Upload Group", "Field", "Required", "Raw value", "Normalized value", "Data type", "Validation status", "Validation note", "Source page", "Source evidence", "Extraction method"]
ITEM_HEADERS = ["Document ID", "Original filename", "Upload Group", "Line #", "Description", "Quantity", "Unit price", "Line total", "Validation status", "Validation note", "Source page", "Source evidence", "Currency", "Details"]
EXCEPTION_HEADERS = ["Document ID", "Original filename", "Relative path", "Upload Group", "Document status", "Exception type", "Field", "Severity", "Reason", "Recommended action"]
STATUS_SHEETS = [("Successful Documents", "success"), ("Partial Documents", "partial"), ("Failed Documents", "failed")]
MONEY = {"Subtotal", "Tax", "Total", "Unit price", "Line total", "Shipping", "Discount"}
EXTRA_KEYS = ("tax_components", "tax_treatment", "charges", "dates", "order_date", "locale", "language", "engine")


def charge_value(a: dict, kind: str):
    return next((c["normalized_value"] for c in a.get("charges") or [] if c["charge_type"] == kind), None)


def tax_summary(a: dict) -> str | None:
    parts = [f"{c['tax_type']}{' ' + c['rate_raw'] if c.get('rate_raw') else ''}: {format(c['amount'], '.2f') if c['amount'] is not None else c['amount_raw']}" + ("" if c["counted"] else " (not counted)") for c in a.get("tax_components") or []]
    return "; ".join(parts) or None
FILLS = {"missing": PatternFill("solid", fgColor="FDE2C4"), "uncertain": PatternFill("solid", fgColor="FFF4B8")}


def row(cells: list, flags: dict | None = None, status: str | None = None) -> dict:
    return {"cells": cells, "flags": flags or {}, "status": status}


SUPPLIER_HEADERS = ["Supplier", "Currency", "Invoices", "Successful", "Partial", "Subtotal", "Subtotal from", "Tax", "Tax from", "Total", "Total from", "Missing amounts", "Uncertain amounts (excluded)", "Notes"]
AMOUNTS = [("subtotal", "Subtotal"), ("tax", "Tax"), ("total", "Total")]


def valid_value(fields: dict, name: str):
    f = fields.get(name)
    return f["normalized_value"] if f and f["validation_status"] == "valid" else None


def supplier_summary(docs: list[dict]) -> dict:
    buckets: dict[tuple, dict] = {}
    for d in docs:
        a = d.get("analysis") or {}
        if d["status"] not in ("success", "partial") or a.get("document_type") != "invoice": continue
        fields = {f["field_name"]: f for f in a.get("fields", [])}
        vendor = valid_value(fields, "vendor") or "(Supplier not found)"
        currency = valid_value(fields, "currency") or "(Currency not stated)"
        b = buckets.setdefault((vendor.casefold(), currency), {"vendor": vendor, "currency": currency, "invoices": 0, "success": 0, "partial": 0, **{k: {"sum": 0.0, "n": 0, "missing": 0, "uncertain": 0} for k, _ in AMOUNTS}})
        b["invoices"] += 1; b[d["status"]] += 1
        for key, _ in AMOUNTS:
            f = fields.get(key); status = f["validation_status"] if f else "missing"
            if status == "valid": b[key]["sum"] += f["normalized_value"]; b[key]["n"] += 1
            else: b[key][status] += 1
    rows = []
    for b in sorted(buckets.values(), key=lambda x: (x["currency"], x["vendor"].casefold())):
        cells, flags, notes = [b["vendor"], b["currency"], b["invoices"], b["success"], b["partial"]], {}, []
        for key, label in AMOUNTS:
            a = b[key]
            cells += [round(a["sum"], 2) if a["n"] else None, f"{a['n']} of {b['invoices']} invoices"]
            if a["missing"]: notes.append(f"{label} missing on {a['missing']} invoice(s)")
            if a["uncertain"]: notes.append(f"{label} uncertain on {a['uncertain']} invoice(s), not summed")
            if a["missing"] or a["uncertain"]: flags[label] = "missing" if not a["n"] else "uncertain"
        if b["currency"].startswith("("): notes.append("Currency not stated; amounts are kept separate from every stated currency")
        cells += [sum(b[k]["missing"] for k, _ in AMOUNTS), sum(b[k]["uncertain"] for k, _ in AMOUNTS), "; ".join(notes) or "All amounts validated"]
        rows.append(row(cells, flags, None))
    return {"headers": SUPPLIER_HEADERS, "rows": rows}


def build_datasets(group: dict, counts: dict, docs: list[dict], include_supplier_summary: bool = False) -> dict:
    documents, fields, items, exceptions = [], [], [], []
    for d in docs:
        a = d.get("analysis") or {}
        by_name = {f["field_name"]: f for f in a.get("fields", [])}
        flags, values = {}, []
        for name in FIELD_ORDER:
            f = by_name.get(name)
            values.append(f.get("normalized_value") if f else None)
            if f and f["validation_status"] in FILLS: flags[LABELS[name]] = f["validation_status"]
        base = [d["id"], group["id"], group["name"]]
        documents.append(row([*base, d["original_name"], d.get("relative_path"), d.get("file_type"), d.get("page_count", 0), a.get("document_type"), d["status"], *values, len(a.get("line_items", [])), ", ".join(LABELS[n] for n in a.get("missing_required", [])), ", ".join(LABELS[n] for n in a.get("uncertain_fields", [])), a.get("failure_reason"), a.get("recommended_action"), charge_value(a, "shipping"), charge_value(a, "discount"), tax_summary(a), a.get("tax_treatment"), (a.get("locale") or {}).get("country_name"), (a.get("order_date") or {}).get("normalized_value"), ", ".join(l["name"] for l in (a.get("language") or {}).get("languages", [])) or None], flags, d["status"]))
        for f in a.get("fields", []):
            fields.append(row([d["id"], d["original_name"], group["name"], f["label"], "Yes" if f["required"] else "No", f["raw_value"], f["normalized_value"], f["data_type"], f["validation_status"], f.get("validation_note"), f["source_page"], f["source_excerpt"], f["extraction_method"]], {"Normalized value": f["validation_status"]} if f["validation_status"] in FILLS else {}, d["status"]))
        for i in a.get("line_items", []):
            items.append(row([d["id"], d["original_name"], group["name"], i["line_number"], i["description"], i["quantity"], i["unit_price"], i["line_total"], i["validation_status"], i.get("validation_note"), i["source_page"], i["source_excerpt"], i.get("currency"), "; ".join(i.get("details") or []) or None], {"Line total": "uncertain"} if i["validation_status"] == "uncertain" else {}, d["status"]))
        for e in a.get("exceptions", []):
            exceptions.append(row([d["id"], d["original_name"], d.get("relative_path"), group["name"], d["status"], e["exception_type"], LABELS.get(e["field"], e["field"]), e["severity"], e["reason"], e["recommended_action"]], {}, d["status"]))
    overview = [["Upload Group", group["name"]], ["Upload Group ID", group["id"]], ["Created", group["created_at"]], ["Exported at", datetime.now(timezone.utc).isoformat()],
                ["Total documents", counts["total"]], ["Successful", counts["success"]], ["Partial", counts["partial"]], ["Failed", counts["failed"]], ["Pages read", counts["pages"]],
                ["Extraction method", "Native PDF text layer with rule-based field matching (no OCR, no AI)"],
                ["Status rules", "Successful = every required field found and all checks passed. Partial = text read but required fields missing or values uncertain. Failed = the file could not be read."]]
    result = {"overview": overview, "documents": {"headers": DOC_HEADERS, "rows": documents}, "fields": {"headers": FIELD_HEADERS, "rows": fields}, "line_items": {"headers": ITEM_HEADERS, "rows": items}, "exceptions": {"headers": EXCEPTION_HEADERS, "rows": exceptions}}
    if include_supplier_summary:
        result["supplier_summary"] = supplier_summary(docs)
        overview.append(["Supplier Summary", "Invoices only (successful and partial). Failed documents are excluded. Each currency is totalled separately. Only validated amounts are summed; missing and uncertain amounts are counted and disclosed per row."])
    return result


def write_sheet(sheet, headers: list[str], rows: list[dict]):
    sheet.append(headers)
    for r in rows:
        sheet.append(r["cells"])
        for header in MONEY.intersection(headers):
            sheet.cell(sheet.max_row, headers.index(header) + 1).number_format = "#,##0.00"
        for header, flag in r["flags"].items():
            sheet.cell(sheet.max_row, headers.index(header) + 1).fill = FILLS[flag]
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF"); cell.fill = PatternFill("solid", fgColor="243B73"); cell.alignment = Alignment(vertical="center")
    sheet.freeze_panes = "A2"; sheet.auto_filter.ref = sheet.dimensions
    for column in sheet.columns:
        sheet.column_dimensions[column[0].column_letter].width = min(max(len(str(c.value or "")) for c in column) + 2, 48)


def to_xlsx(data: dict) -> bytes:
    wb = Workbook(); overview = wb.active; overview.title = "Overview"
    overview.append(["Item", "Value"])
    for item in data["overview"]: overview.append(item)
    for cell in overview[1]: cell.font = Font(bold=True, color="FFFFFF"); cell.fill = PatternFill("solid", fgColor="243B73")
    overview.column_dimensions["A"].width = 22; overview.column_dimensions["B"].width = 90
    for title, status in STATUS_SHEETS:
        write_sheet(wb.create_sheet(title), DOC_HEADERS, [r for r in data["documents"]["rows"] if r["status"] == status])
    if "supplier_summary" in data:
        write_sheet(wb.create_sheet("Supplier Summary"), SUPPLIER_HEADERS, data["supplier_summary"]["rows"])
    write_sheet(wb.create_sheet("Extracted Fields"), FIELD_HEADERS, data["fields"]["rows"])
    write_sheet(wb.create_sheet("Line Items"), ITEM_HEADERS, data["line_items"]["rows"])
    write_sheet(wb.create_sheet("Processing Exceptions"), EXCEPTION_HEADERS, data["exceptions"]["rows"])
    stream = io.BytesIO(); wb.save(stream); return stream.getvalue()


def to_csv(dataset: dict) -> bytes:
    out = io.StringIO(); writer = csv.writer(out, lineterminator="\n")
    writer.writerow(dataset["headers"])
    for r in dataset["rows"]: writer.writerow(["" if c is None else c for c in r["cells"]])
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def to_json(group: dict, counts: dict, docs: list[dict]) -> bytes:
    payload = {"upload_group": {**group, "counts": counts}, "exported_at": datetime.now(timezone.utc).isoformat(), "documents": [{
        "document_id": d["id"], "upload_group_id": group["id"], "original_filename": d["original_name"], "relative_path": d.get("relative_path"), "file_type": d.get("file_type"), "pages": d.get("page_count", 0), "status": d["status"],
        **{k: (d.get("analysis") or {}).get(k) for k in ("document_type", "fields", "line_items", "exceptions", "missing_required", "uncertain_fields", "failure_reason", "recommended_action", "evidence", *EXTRA_KEYS)}} for d in docs]}
    return json.dumps(payload, indent=2, default=str).encode("utf-8")


CSV_FILES = {"documents": "documents.csv", "fields": "extracted_fields.csv", "line_items": "line_items.csv", "exceptions": "processing_exceptions.csv"}


def to_zip(group: dict, counts: dict, docs: list[dict], data: dict) -> bytes:
    stream = io.BytesIO(); stem = slug(group["name"])
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{stem}.xlsx", to_xlsx(data))
        for key, name in CSV_FILES.items(): zf.writestr(name, to_csv(data[key]))
        if "supplier_summary" in data: zf.writestr("supplier_summary.csv", to_csv(data["supplier_summary"]))
        zf.writestr(f"{stem}.json", to_json(group, counts, docs))
        zf.writestr("README.txt", "\n".join(f"{k}: {v}" for k, v in data["overview"]) + "\n\nFiles:\n" + f"- {stem}.xlsx (Overview, Successful/Partial/Failed Documents, Extracted Fields, Line Items, Processing Exceptions)\n" + "".join(f"- {n}\n" for n in CSV_FILES.values()) + f"- {stem}.json (full structured data)\n" + ("- supplier_summary.csv (also the Supplier Summary sheet in the workbook)\n" if "supplier_summary" in data else ""))
    return stream.getvalue()


def slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()[:60] or "upload-group"
