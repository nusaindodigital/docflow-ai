import re
from datetime import datetime
from typing import Any, Optional

from ocr import OCR_ACTION, OCR_NOT_CONFIGURED

ANALYSIS_VERSION = 2
METHOD = "native_pdf_text_rules"
NUMERIC = {"subtotal", "tax", "total"}
FIELD_ORDER = ["vendor", "document_number", "document_date", "due_date", "subtotal", "tax", "total", "currency"]
LABELS = {"vendor": "Vendor / supplier", "document_number": "Document number", "document_date": "Document date", "due_date": "Due date", "subtotal": "Subtotal", "tax": "Tax", "total": "Total", "currency": "Currency"}
SCHEMAS = {
    "invoice": {"required": ["vendor", "document_number", "document_date", "total"], "optional": ["due_date", "subtotal", "tax", "currency"]},
    "receipt": {"required": ["vendor", "document_date", "total"], "optional": ["document_number", "subtotal", "tax", "currency"]},
    "purchase_order": {"required": ["vendor", "document_number", "document_date", "total"], "optional": ["due_date", "subtotal", "tax", "currency"]},
}
CURRENCIES = "USD|EUR|GBP|IDR|MYR|SGD|THB|VND|CNY|JPY|KRW|INR|AED|SAR|AUD|CAD|CHF|BRL|MXN|PLN|NZD|HKD|PHP|ZAR|SEK|NOK|DKK"
DATE = r"(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|[A-Za-z]{3,9}\.?\s+\d{1,2},?\s+\d{4}|\d{1,2}\s+[A-Za-z]{3,9}\.?,?\s+\d{4})"
AMOUNT = r"[ \t]*[:\-]?[ \t]*([^\n]*\d[^\n]*)"
PATTERNS = {
    "vendor": [r"\b(?:vendor|supplier|seller|merchant|billed\s+by|sold\s+by|from)\s*[:\-]\s*([^\n]+)"],
    "document_number": [r"\b(?:invoice|receipt|order|po|document|bill)\s*(?:number|num|no\.?|#)\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-/_.]*)"],
    "document_date": [r"\b(?:invoice|issue|issued|document|receipt|order|transaction|purchase)\s+date\s*[:\-]?\s*" + DATE, r"(?<!due\s)\bdate\s*[:\-]?\s*" + DATE],
    "due_date": [r"\b(?:due\s+date|payment\s+due|due\s+by)\s*[:\-]?\s*" + DATE],
    "subtotal": [r"\bsub\s*-?\s*total\b" + AMOUNT],
    "tax": [r"\b(?:sales\s+tax|tax|vat|gst)\b(?!\s*(?:id|number|no\b|#|reg))(?:\s*\([^)\n]*\))?(?:\s*\d+(?:\.\d+)?\s*%)?" + AMOUNT],
    "total": [r"\b(?:grand\s+total|invoice\s+total|total\s+due|amount\s+due|balance\s+due)\b" + AMOUNT, r"(?<!sub)(?<!sub\s)(?<!sub-)\btotal\b(?!\s*(?:tax|vat|gst|items?\b))" + AMOUNT],
    "currency": [r"\b(" + CURRENCIES + r")\b", r"([€£¥₹])"],
}
SYMBOLS = {"€": "EUR", "£": "GBP", "¥": "JPY", "₹": "INR"}
LINE_ITEM = re.compile(r"^\s*(?P<desc>[A-Za-z][^\n]*?)\s+(?P<qty>\d+(?:\.\d+)?)\s*(?:x|@|pcs|units?|ea)?\s+(?P<unit>[$€£]?\s?\d[\d,]*\.\d{2})\s+(?P<total>[$€£]?\s?\d[\d,]*\.\d{2})\s*$", re.IGNORECASE)
SUMMARY_WORDS = re.compile(r"^\s*(sub\s*-?\s*total|total|tax|vat|gst|amount|balance|grand)", re.IGNORECASE)


def parse_amount(raw: str) -> Optional[float]:
    tokens = re.findall(r"-?\d[\d,.]*\d|\d", raw)
    if not tokens: return None
    token = tokens[-1]
    if "," in token and "." in token:
        token = token.replace(",", "") if token.rfind(".") > token.rfind(",") else token.replace(".", "").replace(",", ".")
    elif token.count(",") == 1 and len(token.rsplit(",", 1)[1]) == 2:
        token = token.replace(",", ".")
    else:
        token = token.replace(",", "")
    try: return round(float(token), 2)
    except ValueError: return None


def parse_date(raw: str) -> tuple[str, Optional[str]]:
    text = re.sub(r"(?<=[A-Za-z])\.", "", raw.strip()).replace(",", "")
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y"):
        try: return datetime.strptime(text, fmt).date().isoformat(), None
        except ValueError: pass
    match = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", text)
    if match:
        a, b, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
        year = year + 2000 if year < 100 else year
        if a > 12 and b <= 12: day, month = a, b
        elif b > 12 and a <= 12: month, day = a, b
        elif a == b: day = month = a
        else: return raw, "Ambiguous day/month order"
        try: return datetime(year, month, day).date().isoformat(), None
        except ValueError: return raw, "Date is not a valid calendar date"
    return raw, "Date format not recognised"


def detect_type(text: str) -> str:
    lowered = text.lower()
    if "purchase order" in lowered: return "purchase_order"
    if "invoice" in lowered: return "invoice"
    if "receipt" in lowered: return "receipt"
    return "other"


def line_at(page_text: str, pos: int) -> str:
    start = page_text.rfind("\n", 0, pos) + 1; end = page_text.find("\n", pos)
    return page_text[start: end if end != -1 else len(page_text)].strip()[:240]


def find_field(name: str, pages: list[str]) -> Optional[dict]:
    for pattern in PATTERNS[name]:
        for index, page in enumerate(pages):
            match = re.search(pattern, page, re.IGNORECASE)
            if match: return {"raw": match.group(1).strip(), "page": index + 1, "excerpt": line_at(page, match.start(1))}
    return None


def build_field(name: str, required: bool, hit: Optional[dict]) -> dict:
    field = {"field_name": name, "label": LABELS[name], "required": required, "raw_value": None, "normalized_value": None, "data_type": "number" if name in NUMERIC else "date" if "date" in name else "text", "validation_status": "missing", "validation_note": "Not found in the document text", "source_page": None, "source_excerpt": None, "extraction_method": METHOD}
    if not hit: return field
    raw = hit["raw"]; note = None
    if name in NUMERIC:
        value = parse_amount(raw); note = None if value is not None else "No numeric amount found"
    elif "date" in name:
        value, note = parse_date(raw)
    elif name == "currency":
        value = SYMBOLS.get(raw, raw.upper())
    else:
        value = raw.strip(" \t:;-")[:160]
    field.update({"raw_value": raw, "normalized_value": value, "validation_status": "uncertain" if note else "valid", "validation_note": note, "source_page": hit["page"], "source_excerpt": hit["excerpt"]})
    return field


def extract_line_items(pages: list[str]) -> list[dict]:
    items = []
    for index, page in enumerate(pages):
        for line in page.splitlines():
            match = LINE_ITEM.match(line)
            if not match or SUMMARY_WORDS.match(match.group("desc")): continue
            qty, unit, total = float(match.group("qty")), parse_amount(match.group("unit")), parse_amount(match.group("total"))
            valid = unit is not None and total is not None and abs(qty * unit - total) <= 0.02
            items.append({"line_number": len(items) + 1, "description": match.group("desc").strip(), "quantity": qty, "unit_price": unit, "line_total": total, "validation_status": "valid" if valid else "uncertain", "validation_note": None if valid else "Quantity × unit price does not equal line total", "source_page": index + 1, "source_excerpt": line.strip()[:240]})
    return items


def exception(kind: str, field: Optional[str], severity: str, reason: str, action: str) -> dict:
    return {"exception_type": kind, "field": field, "severity": severity, "reason": reason, "recommended_action": action}


def failure_result(reason: str, action: str, kind: str = "processing_failed") -> dict:
    return {"status": "failed", "document_type": None, "fields": [], "line_items": [], "exceptions": [exception(kind, None, "error", reason, action)], "missing_required": [], "uncertain_fields": [], "failure_reason": reason, "recommended_action": action, "evidence": []}


def cross_check(fields: dict, items: list[dict], problems: list[dict]):
    sub, tax, total = (fields.get(k) for k in ("subtotal", "tax", "total"))
    values = {k: f["normalized_value"] for k, f in fields.items() if f["validation_status"] == "valid"}
    if all(k in values for k in ("subtotal", "tax", "total")) and abs(values["subtotal"] + values["tax"] - values["total"]) > 0.02:
        total.update(validation_status="uncertain", validation_note=f"Subtotal {values['subtotal']} + tax {values['tax']} does not equal total {values['total']}")
    if items and all(i["validation_status"] == "valid" for i in items):
        target_key = "subtotal" if "subtotal" in values else "total" if "total" in values and not tax else None
        if target_key and abs(sum(i["line_total"] for i in items) - values[target_key]) > 0.02:
            problems.append(exception("line_items_mismatch", "line_items", "warning", f"Line item totals ({round(sum(i['line_total'] for i in items), 2)}) do not add up to the {target_key} ({values[target_key]}).", "Check the line items against the source document."))
    if "document_date" in values and "due_date" in values and values["due_date"] < values["document_date"]:
        fields["due_date"].update(validation_status="uncertain", validation_note="Due date is before the document date")


def analyze_pages(pages: list[str]) -> dict:
    text = "\n".join(pages).strip()
    if not text:
        return failure_result("The PDF has no readable text layer (it looks scanned or image-only) and OCR is not configured.", OCR_ACTION, OCR_NOT_CONFIGURED)
    evidence = [{"page": i + 1, "excerpt": page.strip()[:300]} for i, page in enumerate(pages) if page.strip()]
    document_type = detect_type(text)
    if document_type == "other":
        result = {"status": "partial", "document_type": "other", "fields": [], "line_items": [], "missing_required": [], "uncertain_fields": [], "failure_reason": None, "evidence": evidence,
                  "exceptions": [exception("unrecognized_document_type", None, "warning", "Text was extracted, but the document was not recognised as an invoice, receipt or purchase order, so no fields could be validated.", "Review the document manually; only invoices, receipts and purchase orders are supported in this release.")]}
        result["recommended_action"] = result["exceptions"][0]["recommended_action"]
        return result
    schema = SCHEMAS[document_type]
    fields = {name: build_field(name, name in schema["required"], find_field(name, pages)) for name in FIELD_ORDER if name in schema["required"] + schema["optional"]}
    items = extract_line_items(pages)
    problems: list[dict] = []
    cross_check(fields, items, problems)
    exceptions = []
    for f in fields.values():
        if f["validation_status"] == "missing":
            exceptions.append(exception("missing_required_field" if f["required"] else "missing_optional_field", f["field_name"], "error" if f["required"] else "info", f"{f['label']} was not found in the document text.", "Check the source document and enter the value manually." if f["required"] else "No action needed unless this value is expected."))
        elif f["validation_status"] == "uncertain":
            exceptions.append(exception("uncertain_value", f["field_name"], "warning", f"{f['label']}: {f['validation_note']}.", "Confirm the value against the source document."))
    for item in items:
        if item["validation_status"] == "uncertain":
            exceptions.append(exception("uncertain_line_item", f"line {item['line_number']}", "warning", f"Line {item['line_number']} ({item['description']}): {item['validation_note']}.", "Confirm the line against the source document."))
    exceptions += problems
    missing_required = [f["field_name"] for f in fields.values() if f["required"] and f["validation_status"] == "missing"]
    uncertain = [f["field_name"] for f in fields.values() if f["validation_status"] == "uncertain"]
    blocking = missing_required or uncertain or any(i["validation_status"] == "uncertain" for i in items) or problems
    status = "partial" if blocking else "success"
    action = None if status == "success" else "Review the processing exceptions for this document and confirm or complete the flagged values."
    return {"status": status, "document_type": document_type, "fields": list(fields.values()), "line_items": items, "exceptions": exceptions, "missing_required": missing_required, "uncertain_fields": uncertain, "failure_reason": None, "recommended_action": action, "evidence": evidence}


def unsupported_result(extension: str) -> dict:
    if extension in {"jpg", "jpeg", "png", "tiff"}:
        return failure_result(f"Image files (.{extension}) need OCR, and OCR is not configured.", OCR_ACTION, OCR_NOT_CONFIGURED)
    if extension in {"docx", "xlsx", "csv"}:
        return failure_result(f".{extension} files have no extraction adapter in this release.", "Save or export the document as PDF and upload it again.", "format_not_supported")
    return failure_result(f"The file type '.{extension or 'unknown'}' is not supported.", "Upload PDF files, or a ZIP containing PDF files.", "unsupported_file_type")


def field_value(analysis: dict, name: str) -> Any:
    return next((f.get("normalized_value") for f in analysis.get("fields", []) if f["field_name"] == name), None)
