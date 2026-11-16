import re
import unicodedata
from datetime import datetime
from typing import Any, Optional

from invoice_parts import extract_line_items, extract_tax_components, find_amount, find_dates, find_document_number, find_vendor, line_at
from language_detect import detect_language
from locale_intel import ZERO_DECIMAL, detect_country, detect_currency, detect_number_style, infer_date_order, parse_amount_ex, parse_date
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
ENGINE = "native_pdf_text_rules_v3"
SYMBOL_BREAK = re.compile(r"([₹€£$¥₩₫฿₱₽₺])[ \t]*\n[ \t]*(?=\d)")
SPACES = re.compile(r"[\u00a0\u202f\u2007\u2009\u200a]")
BIDI_CONTROLS = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069\u061c]")
PRESENTATION_FORMS = re.compile(r"[\ufb50-\ufdff\ufe70-\ufeff]+")
DOC_TYPES = [("purchase_order", r"purchase order|bestellung|bon de commande|orden de compra|pedido de compra|ordine d'acquisto|inkooporder|pesanan pembelian|采购订单|採購訂單|注文書|発注書|발주서|أمر شراء"),
             ("invoice", r"invoice|rechnung|facture|factura|fatura|fattura|factuur|faktur|invois|faktura|счет|счёт|hóa đơn|发票|發票|請求書|인보이스|청구서|세금계산서|فاتورة|فاکتور|חשבונית|ใบแจ้งหนี้|ใบกำกับภาษี|बीजक|चालान|চালান"),
             ("receipt", r"receipt|quittung|kassenbon|reçu|recibo|ricevuta|kwitansi|struk|resit|收据|收據|領収書|영수증|إيصال|קבלה")]


def parse_amount(raw: str) -> Optional[float]:
    return parse_amount_ex(raw)[0]


def normalize_pages(pages: list[str]) -> list[str]:
    out = []
    for p in pages:
        p = PRESENTATION_FORMS.sub(lambda m: unicodedata.normalize("NFKC", m.group(0)), BIDI_CONTROLS.sub("", p))
        out.append(SYMBOL_BREAK.sub(r"\1", SPACES.sub(" ", p)))
    return out


ARABIC_CHECK = ["فاتورة", "الإجمالي", "تاريخ", "المورد", "ضريبة", "رقم", "المجموع", "الكمية", "חשבונית", "תאריך", "סה\"כ"]


def rtl_visual_order(text: str) -> bool:
    """True when RTL keywords only appear reversed (PDF stored the text in visual order)."""
    normal = sum(text.count(w) for w in ARABIC_CHECK); reversed_hits = sum(text.count(w[::-1]) for w in ARABIC_CHECK)
    return reversed_hits > normal


RTL_CHAR = re.compile(r"[\u0590-\u05ff\u0600-\u06ff\u0750-\u077f]")
LTR_RUN = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-/.:#_]*[A-Za-z0-9]|[A-Za-z0-9]")


def repair_rtl_line(line: str) -> str:
    """Undo visual-order extraction: reverse the line, then restore the internal order of Latin/ASCII-digit runs."""
    if not RTL_CHAR.search(line): return line
    fixed = LTR_RUN.sub(lambda m: m.group(0)[::-1], line.strip()[::-1])
    m = re.match(r"^([A-Za-z0-9][^\u0590-\u06ff]*)([\u0590-\u06ff].*?[:：])\s*$", fixed)
    return f"{m.group(2)} {m.group(1).strip()}" if m else fixed


def repair_rtl(page: str) -> str:
    return "\n".join(repair_rtl_line(l) for l in page.split("\n"))


def page_of(pages: list[str], pos: int) -> int:
    for i, p in enumerate(pages):
        if pos <= len(p): return i
        pos -= len(p) + 1
    return len(pages) - 1


def detect_type(text: str) -> str:
    lowered = text.lower()
    for name, pattern in DOC_TYPES:
        if re.search(pattern, lowered): return name
    return "other"


def build_field(name: str, required: bool, hit: Optional[dict]) -> dict:
    field = {"field_name": name, "label": LABELS[name], "required": required, "raw_value": None, "normalized_value": None, "data_type": "number" if name in NUMERIC else "date" if "date" in name else "text", "validation_status": "missing", "validation_note": "Not found in the document text", "source_page": None, "source_excerpt": None, "extraction_method": METHOD}
    if not hit: return field
    raw = hit["raw"]; note = None
    if "value" in hit:
        value, note = hit["value"], hit.get("note")
    elif "date" in name:
        value, note = parse_date(raw)
    else:
        value = raw.strip(" \t:;-")[:160]
    field.update({"raw_value": raw, "normalized_value": value, "validation_status": "uncertain" if note else "valid", "validation_note": note or hit.get("info"), "source_page": hit["page"], "source_excerpt": hit["excerpt"]})
    return field


def date_hit(d: Optional[dict], note: Optional[str] = None) -> Optional[dict]:
    if not d: return None
    status_note = d["validation_note"] if d["validation_status"] == "uncertain" else None
    return {"raw": d["raw_value"], "page": d["source_page"], "excerpt": d["source_excerpt"], "value": d["normalized_value"] or d["raw_value"], "note": status_note or note, "info": None if status_note else d["validation_note"]}


def pick_dates(dates: list[dict], document_type: str) -> tuple[Optional[dict], Optional[dict]]:
    first = lambda t: next((d for d in dates if d["date_type"] == t), None)
    due = date_hit(first("due_date"))
    doc = first("invoice_date") or first("date")
    if doc: return date_hit(doc), due
    order = first("order_date")
    if order and document_type == "purchase_order": return date_hit(order), due
    return None, due


def currency_hit(cur: Optional[dict], pages: list[str]) -> Optional[dict]:
    if not cur: return None
    text = "\n".join(pages); index = page_of(pages, cur["pos"])
    return {"raw": cur["raw"], "page": index + 1, "excerpt": line_at(text, cur["pos"]), "value": cur["value"] or cur["raw"], "note": cur["note"], "info": cur.get("info")}


def tax_hit(comps: list[dict]) -> Optional[dict]:
    counted = [c for c in comps if c["counted"]]
    if not counted: return None
    raw = " + ".join(" ".join(x for x in (c["amount_raw"], c["rate_raw"], c["tax_type"]) if x) for c in counted)
    bad = next((c["amount_note"] for c in counted if c["amount"] is None), None)
    inclusive = {c["inclusive"] for c in counted}
    note = bad or ("Some tax lines are marked as included in the total and others are not" if len(inclusive) > 1 else None)
    value = None if bad else round(sum(c["amount"] for c in counted), 2)
    info = f"Sum of {len(counted)} tax components" + (" (" + " + ".join(f"{c['tax_type']} {c['amount']}" for c in counted) + ")" if len(counted) > 1 else "") + ("; stated as included in the total" if inclusive == {True} else "")
    return {"raw": raw[:200], "page": counted[0]["source_page"], "excerpt": " | ".join(dict.fromkeys(c["source_excerpt"] for c in counted))[:240], "value": value, "note": note, "info": info if len(counted) > 1 or inclusive == {True} else None}


def charge(pages, kind, style, zero_dec) -> Optional[dict]:
    hit = find_amount(pages, kind, style, zero_dec)
    if not hit: return None
    return {"charge_type": kind, "raw_value": hit["token"], "normalized_value": hit["value"], "validation_status": "uncertain" if hit["note"] else "valid", "validation_note": hit["note"], "source_page": hit["page"], "source_excerpt": hit["excerpt"]}


def exception(kind: str, field: Optional[str], severity: str, reason: str, action: str) -> dict:
    return {"exception_type": kind, "field": field, "severity": severity, "reason": reason, "recommended_action": action}


def failure_result(reason: str, action: str, kind: str = "processing_failed") -> dict:
    return {"status": "failed", "document_type": None, "fields": [], "line_items": [], "exceptions": [exception(kind, None, "error", reason, action)], "missing_required": [], "uncertain_fields": [], "failure_reason": reason, "recommended_action": action, "evidence": []}


def close(a: float, b: float) -> bool:
    return abs(a - b) <= 0.02


def cross_check(fields: dict, items: list[dict], problems: list[dict], charges: list[dict], comps: list[dict]) -> Optional[str]:
    tax, total = fields.get("tax"), fields.get("total")
    values = {k: f["normalized_value"] for k, f in fields.items() if f["validation_status"] == "valid"}
    ship = sum(c["normalized_value"] for c in charges if c["charge_type"] == "shipping" and c["validation_status"] == "valid")
    disc = sum(abs(c["normalized_value"]) for c in charges if c["charge_type"] == "discount" and c["validation_status"] == "valid")
    counted = [c for c in comps if c["counted"]]
    treatment = None if not counted else "inclusive" if all(c["inclusive"] for c in counted) else "exclusive" if not any(c["inclusive"] for c in counted) else "mixed"
    if "subtotal" in values and "total" in values:
        base = round(values["subtotal"] + ship - disc, 2); tax_value = values.get("tax")
        parts = f"Subtotal {values['subtotal']}" + (f" + shipping {ship}" if ship else "") + (f" − discount {disc}" if disc else "")
        if tax_value is not None and treatment != "inclusive" and close(base + tax_value, values["total"]): treatment = "exclusive"
        elif tax_value is not None and close(base, values["total"]):
            if treatment != "inclusive":
                tax["validation_note"] = ((tax.get("validation_note") or "") + "; " if tax.get("validation_note") else "") + f"Tax treated as included in the total: {parts} = total {values['total']}"
            treatment = "inclusive"
        elif not (tax_value is None and close(base, values["total"])):
            total.update(validation_status="uncertain", validation_note=f"{parts}" + (f" + tax {tax_value}" if tax_value is not None else "") + f" does not equal total {values['total']}")
    if treatment == "mixed" and tax and tax["validation_status"] == "valid":
        tax.update(validation_status="uncertain", validation_note="Some tax lines are marked as included in the total and others are not")
    price_unclear = [i for i in items if i["validation_note"] == "Single price column: unit price or line total is unclear"]
    if price_unclear and "subtotal" in values and close(sum(i["line_total"] for i in items if i["line_total"] is not None), values["subtotal"]):
        for i in price_unclear:
            i.update(unit_price=round(i["line_total"] / i["quantity"], 2), validation_status="valid", validation_note="Price column read as line total (line totals add up to the subtotal); unit price derived")
    if items and all(i["validation_status"] == "valid" for i in items):
        target_key = "subtotal" if "subtotal" in values else "total" if "total" in values and not counted and not charges else None
        if target_key and abs(sum(i["line_total"] for i in items) - values[target_key]) > 0.02:
            problems.append(exception("line_items_mismatch", "line_items", "warning", f"Line item totals ({round(sum(i['line_total'] for i in items), 2)}) do not add up to the {target_key} ({values[target_key]}).", "Check the line items against the source document."))
    if "document_date" in values and "due_date" in values and values["due_date"] < values["document_date"]:
        fields["due_date"].update(validation_status="uncertain", validation_note="Due date is before the document date")
    return treatment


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
    norm = normalize_pages(pages)
    rtl_repaired = rtl_visual_order("\n".join(norm))
    if rtl_repaired: norm = [repair_rtl(p) for p in norm]
    norm_text = "\n".join(norm)
    locale = detect_country(norm_text)
    style = detect_number_style(norm_text) or locale.get("number_style")
    cur = detect_currency(norm_text, locale)
    zero_dec = bool(cur and cur["value"] in ZERO_DECIMAL)
    order, order_source = infer_date_order(norm_text, locale if locale["country"] else None)
    locale.update(date_order=order, date_order_source=order_source, number_style=style)
    dates = find_dates(norm, order, order_source)
    doc_date, due = pick_dates(dates, document_type)
    comps = extract_tax_components(norm, style, zero_dec)
    charges = [c for c in (charge(norm, "shipping", style, zero_dec), charge(norm, "discount", style, zero_dec)) if c]
    hits = {"vendor": find_vendor(norm), "document_number": find_document_number(norm), "document_date": doc_date, "due_date": due,
            "subtotal": find_amount(norm, "subtotal", style, zero_dec), "tax": tax_hit(comps), "total": find_amount(norm, "total", style, zero_dec), "currency": currency_hit(cur, norm)}
    fields = {name: build_field(name, name in schema["required"], hits[name]) for name in FIELD_ORDER if name in schema["required"] + schema["optional"]}
    order_date = next((d for d in dates if d["date_type"] == "order_date"), None)
    if order_date and fields["document_date"]["validation_status"] == "missing":
        fields["document_date"]["validation_note"] = f"No invoice date is printed. The Order Date ({order_date['raw_value']}) is kept separately as order_date and is not used as the invoice date."
    language = detect_language(norm_text)
    items = extract_line_items(norm, cur["value"] if cur else None, style, zero_dec)
    problems: list[dict] = []
    treatment = cross_check(fields, items, problems, charges, comps)
    exceptions = []
    for f in fields.values():
        if f["validation_status"] == "missing":
            exceptions.append(exception("missing_required_field" if f["required"] else "missing_optional_field", f["field_name"], "error" if f["required"] else "info", f"{f['label']} was not found in the document text." + (f" {f['validation_note']}" if f["validation_note"] != "Not found in the document text" else ""), "Check the source document and enter the value manually." if f["required"] else "No action needed unless this value is expected."))
        elif f["validation_status"] == "uncertain":
            exceptions.append(exception("uncertain_value", f["field_name"], "warning", f"{f['label']}: {f['validation_note']}.", "Confirm the value against the source document."))
    for item in items:
        if item["validation_status"] == "uncertain":
            exceptions.append(exception("uncertain_line_item", f"line {item['line_number']}", "warning", f"Line {item['line_number']} ({item['description']}): {item['validation_note']}.", "Confirm the line against the source document."))
    exceptions += problems
    if rtl_repaired:
        exceptions.append(exception("rtl_text_reordered", None, "info", "Right-to-left text was stored in visual (reversed) order in the PDF text layer and was put back into reading order before extraction.", "No action needed unless a value looks wrong; the original text is kept under Source text."))
    language["rtl_visual_order_repaired"] = rtl_repaired
    missing_required = [f["field_name"] for f in fields.values() if f["required"] and f["validation_status"] == "missing"]
    uncertain = [f["field_name"] for f in fields.values() if f["validation_status"] == "uncertain"]
    blocking = missing_required or uncertain or any(i["validation_status"] == "uncertain" for i in items) or problems
    status = "partial" if blocking else "success"
    action = None if status == "success" else "Review the processing exceptions for this document and confirm or complete the flagged values."
    return {"status": status, "document_type": document_type, "fields": list(fields.values()), "line_items": items, "exceptions": exceptions, "missing_required": missing_required, "uncertain_fields": uncertain, "failure_reason": None, "recommended_action": action, "evidence": evidence,
            "tax_components": comps, "tax_treatment": treatment, "charges": charges, "dates": dates, "order_date": order_date, "locale": locale, "language": language, "engine": ENGINE}


def unsupported_result(extension: str) -> dict:
    if extension in {"jpg", "jpeg", "png", "tiff"}:
        return failure_result(f"Image files (.{extension}) need OCR, and OCR is not configured.", OCR_ACTION, OCR_NOT_CONFIGURED)
    if extension in {"docx", "xlsx", "csv"}:
        return failure_result(f".{extension} files have no extraction adapter in this release.", "Save or export the document as PDF and upload it again.", "format_not_supported")
    return failure_result(f"The file type '.{extension or 'unknown'}' is not supported.", "Upload PDF files, or a ZIP containing PDF files.", "unsupported_file_type")


def field_value(analysis: dict, name: str) -> Any:
    return next((f.get("normalized_value") for f in analysis.get("fields", []) if f["field_name"] == name), None)
