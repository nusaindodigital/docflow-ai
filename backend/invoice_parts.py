# Field finders for invoices/receipts/POs: labelled values, vendor, amounts, dates, tax components and line items.
import re
from typing import Optional

import field_dictionary as fd
from locale_intel import DATE_VALUE, NUM, SYM, parse_amount_ex, parse_date, to_ascii_digits

COLON = r"[ \t]*[:：\-–#]?[ \t]*"
I = re.IGNORECASE
LABEL_RE = {k: re.compile(fd.alt(v), I) for k, v in {"vendor": fd.VENDOR, "number": fd.DOCUMENT_NUMBER, "subtotal": fd.SUBTOTAL, "total_strong": fd.TOTAL_STRONG,
                                                      "total_plain": fd.TOTAL_PLAIN, "shipping": fd.SHIPPING, "discount": fd.DISCOUNT}.items()}
DATE_RE = {k: re.compile(fd.alt(v), I) for k, v in fd.DATE_TYPES.items()}
TAX_RE = re.compile(fd.alt(fd.TAX_TERMS) + r"\.?", I)
INCLUSIVE_RE = re.compile(fd.alt(fd.INCLUSIVE), I)
SUMMARY_RE = re.compile(r"^\s*(?:" + "|".join(fd.alt(v) for v in (fd.SUBTOTAL, fd.TOTAL_STRONG, fd.TOTAL_PLAIN, fd.SHIPPING, fd.DISCOUNT, fd.TAX_TERMS)) + r")", I)
MONEY = r"(?:" + SYM + r"[ \t]?)?-?(?:" + NUM + r")(?:[ \t]?" + SYM + r")?"
RATE = r"\(?[ \t]*@?[ \t]*(?P<rate>\d{1,2}(?:[.,٫]\d{1,3})?)[ \t]*[%٪][ \t]*\)?"
MT = r"(?:" + SYM + r"[ \t]?)?-?(?:\d{1,3}(?: \d{3})+,\d{2}|\d(?:[\d.,'٫٬]*\d)?)(?:[ \t]?" + SYM + r")?"
HAS_MARK = re.compile(SYM + r"|[.,٫]\d{1,2}$|[.,٫]\d{1,2}\D*$")
CHARGE_NOT_BEFORE = re.compile(r"^\s*(?:date|address|details|method|to\b|from\b|info|note|terms|mode|via|type|status|instructions)", I)
DOCUMENT_NUMBER_OLD = re.compile(r"\b(?:invoice|receipt|order|po|document|bill)\s*(?:number|num|no\.?|#)\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-/_.]*)", I)


def line_at(page_text: str, pos: int) -> str:
    start = page_text.rfind("\n", 0, pos) + 1; end = page_text.find("\n", pos)
    return page_text[start: end if end != -1 else len(page_text)].strip()[:240]


def prev_word(text: str) -> str:
    words = re.findall(r"[^\W_]+", text)
    return words[-1].lower() if words else ""


def next_nonempty(lines: list[str], i: int) -> Optional[int]:
    return next((j for j in range(i + 1, min(i + 3, len(lines))) if lines[j].strip()), None)


def labelled_hits(pages: list[str], label_re, line_start: bool = False):
    """Yields (page_no, label_text, prefix, value_text, excerpt); value comes from the same line or, for a bare label line, the next line."""
    for p, page in enumerate(pages):
        lines = page.splitlines()
        for i, line in enumerate(lines):
            for m in label_re.finditer(line):
                prefix, rest = line[:m.start()], line[m.end():]
                if line_start and prefix.strip(): continue
                value = re.sub(r"^" + COLON, "", rest).strip()
                excerpt = line.strip()
                if not value and not prefix.strip():
                    j = next_nonempty(lines, i)
                    if j is None: continue
                    value = lines[j].strip(); excerpt = f"{line.strip()} {value}"
                if value: yield p + 1, m.group(0), prefix, value, excerpt[:240], rest


def find_document_number(pages: list[str]) -> Optional[dict]:
    for p, page in enumerate(pages):
        m = DOCUMENT_NUMBER_OLD.search(page)
        if m: return {"raw": m.group(1).strip(), "page": p + 1, "excerpt": line_at(page, m.start(1))}
    for page_no, label, _, value, excerpt, _ in labelled_hits(pages, LABEL_RE["number"]):
        m = re.match(r"([A-Z0-9][A-Z0-9\-/_.]*)", value, I)
        if m and re.search(r"\d", m.group(1)): return {"raw": m.group(1), "page": page_no, "excerpt": excerpt}
    return None


def clean_vendor(value: str) -> Optional[str]:
    value = re.split(r"\s{2,}|\t", value.strip())[0].strip(" \t:;-–,")
    if not re.search(r"[^\W\d_]", value) or len(value) < 2 or "@" in value or LABEL_RE["vendor"].fullmatch(value): return None
    if re.match(r"^(?:billing|shipping|bill to|ship to|invoice|address|details|customer)\b", value, I): return None
    return value[:160]


def find_vendor(pages: list[str]) -> Optional[dict]:
    candidates = []
    for page_no, label, prefix, value, excerpt, rest in labelled_hits(pages, LABEL_RE["vendor"]):
        has_colon = bool(re.match(r"[ \t]*[:：]", rest))
        if prefix.strip() and not has_colon: continue
        if label.lower() in fd.VENDOR_COLON_ONLY and not has_colon: continue
        if prev_word(prefix) in fd.VENDOR_NOT_BEFORE: continue
        name = clean_vendor(value)
        if name: candidates.append({"raw": name, "page": page_no, "excerpt": excerpt, "label": label, "value": name})
    if not candidates: return None
    distinct = list(dict.fromkeys(c["raw"] for c in candidates))
    hit = candidates[0]
    if len({d.casefold() for d in distinct}) > 1:
        hit = {**hit, "note": "Several vendor candidates found: " + "; ".join(distinct[:4])}
    return hit


def amount_hit(page_no, value, excerpt, style, zero_dec, strict=False) -> Optional[dict]:
    parsed, note, token = parse_amount_ex(value, style, zero_dec)
    if token is None or (strict and not HAS_MARK.search(token)): return None
    return {"raw": value[:120], "page": page_no, "excerpt": excerpt, "value": parsed, "note": note, "token": token}


def find_amount(pages, key, style, zero_dec) -> Optional[dict]:
    if key == "subtotal":
        for page_no, _, _, value, excerpt, _ in labelled_hits(pages, LABEL_RE["subtotal"]):
            hit = amount_hit(page_no, value, excerpt, style, zero_dec)
            if hit: return hit
        return None
    if key == "total":
        for page_no, _, prefix, value, excerpt, _ in labelled_hits(pages, LABEL_RE["total_strong"]):
            if prev_word(prefix) in fd.TOTAL_NOT_AFTER: continue
            hit = amount_hit(page_no, value, excerpt, style, zero_dec)
            if hit: return hit
        last = None
        for page_no, _, prefix, value, excerpt, rest in labelled_hits(pages, LABEL_RE["total_plain"]):
            if prev_word(prefix) in fd.TOTAL_NOT_AFTER or fd.TOTAL_NOT_BEFORE.match(rest): continue
            last = amount_hit(page_no, value, excerpt, style, zero_dec) or last
        return last
    for page_no, _, _, value, excerpt, rest in labelled_hits(pages, LABEL_RE[key], line_start=True):
        if CHARGE_NOT_BEFORE.match(rest) or SINGLE.match(excerpt): continue
        hit = amount_hit(page_no, value, excerpt, style, zero_dec, strict=True)
        if hit: return hit
    return None


def find_dates(pages: list[str], order: Optional[str], order_source: Optional[str]) -> list[dict]:
    found = []
    for p, page in enumerate(pages):
        lines = page.splitlines()
        for i, line in enumerate(lines):
            spans = []
            for date_type, rx in DATE_RE.items():
                for m in rx.finditer(line):
                    if any(s <= m.start() < e or s < m.end() <= e for s, e in spans): continue
                    rest = line[m.end():]; excerpt = line.strip()
                    v = re.match(COLON + DATE_VALUE, rest, I)
                    if not v and not re.sub(COLON, "", rest).strip():
                        j = next_nonempty(lines, i)
                        if j is not None:
                            v = re.match(r"\s*" + DATE_VALUE, lines[j], I); excerpt = f"{line.strip()} {lines[j].strip()}"
                    if not v: continue
                    spans.append((m.start(), m.end()))
                    raw = v.group(1).strip()
                    value, note = parse_date(raw)
                    info = None
                    if note == "Ambiguous day/month order" and order:
                        value, note = parse_date(raw, order); info = f"Day/month order ({order}) inferred from {order_source}"
                    found.append({"date_type": date_type, "label": m.group(0), "raw_value": raw, "normalized_value": value if not note else None, "validation_status": "uncertain" if note else "valid",
                                  "validation_note": note or info, "source_page": p + 1, "source_excerpt": excerpt[:240], "_pos": (p, i, m.start())})
    found.sort(key=lambda d: d.pop("_pos"))
    return found


def extract_tax_components(pages: list[str], style, zero_dec) -> list[dict]:
    comps = []
    for p, page in enumerate(pages):
        lines = page.splitlines(); offset = 0
        for i, line in enumerate(lines):
            for m in TAX_RE.finditer(line):
                after = line[m.end():]
                if fd.TAX_NOT_BEFORE.match(after): continue
                amount_raw = rate = None; excerpt = line.strip()
                f = re.match(r"[ \t]*(?:" + RATE + r")?[ \t]*(?:[:：\-–][ \t]*)?(?P<amt>" + MONEY + r")(?![ \t]*[%٪])", after)
                if f: amount_raw, rate = f.group("amt"), f.group("rate")
                elif not re.sub(r"[ \t]*(?:" + RATE + r")?[ \t]*[:：\-–]?[ \t]*", "", after, count=1).strip() and not line[:m.start()].strip():
                    j = next_nonempty(lines, i)
                    rate_m = re.match(r"[ \t]*" + RATE, after)
                    nxt = re.match(r"\s*(?P<amt>" + MONEY + r")(?![ \t]*%)", lines[j]) if j is not None else None
                    if nxt: amount_raw, rate = nxt.group("amt"), rate_m.group("rate") if rate_m else None; excerpt = f"{line.strip()} {lines[j].strip()}"
                if amount_raw is None:
                    b = re.search(r"(?P<amt>" + MONEY + r")[ \t]*(?:" + RATE + r")?[ \t]*$", line[:m.start()])
                    if b and re.search(SYM + r"|[.,]\d{2}", b.group("amt")): amount_raw, rate = b.group("amt"), b.group("rate")
                if amount_raw is None: continue
                value, note, _ = parse_amount_ex(amount_raw, style, zero_dec)
                pos = offset + m.start()
                window = page[max(0, pos - 80):pos] + " " + line[:m.start()]
                comps.append({"tax_type": re.sub(r"\.$", "", m.group(0)).upper() if len(m.group(0)) <= 6 else m.group(0).strip(), "rate_raw": f"{rate}%" if rate else None,
                              "rate": float(to_ascii_digits(rate).replace(",", ".")) if rate else None, "amount_raw": amount_raw.strip(), "amount": value, "amount_note": note,
                              "inclusive": bool(INCLUSIVE_RE.search(window)), "counted": True, "note": None, "source_page": p + 1, "source_excerpt": excerpt[:240]})
            offset += len(line) + 1
    seen = set()
    for c in comps:
        key = (c["tax_type"], c["amount"], c["rate"])
        if key in seen: c.update(counted=False, note="Duplicate of an earlier tax line; counted once")
        seen.add(key)
    for c in comps:
        others = [o for o in comps if o is not c and o["counted"] and o["amount"] is not None]
        if c["counted"] and c["amount"] is not None and others and abs(sum(o["amount"] for o in others) - c["amount"]) <= 0.02 and (len(others) >= 2 or c["tax_type"].lower() in {"tax", "total tax", "tax total"}):
            c.update(counted=False, note="Aggregate of the other tax lines; not added again")
    return comps


def item_value(raw: str, style, zero_dec) -> Optional[float]:
    return parse_amount_ex(raw, style, zero_dec)[0]


SUMMARY_ONLY_RE = re.compile(r"^\s*(?:" + "|".join(fd.alt(v) for v in (fd.SUBTOTAL, fd.TOTAL_STRONG, fd.TOTAL_PLAIN, fd.TAX_TERMS)) + r")", I)


def make_item(desc, qty_raw, monies, mode, details, page_no, excerpt, currency, style, zero_dec) -> Optional[dict]:
    desc = desc.strip(" \t:-")
    billed_row = mode == "two" and len(monies) >= 2
    if not desc or not monies or (SUMMARY_ONLY_RE if billed_row else SUMMARY_RE).match(desc): return None
    qty = float(to_ascii_digits(qty_raw).replace(",", ".")); vals = [item_value(m, style, zero_dec) for m in monies]
    unit = total = None; note = None; status = "valid"
    if mode == "two" and len(vals) >= 2: unit, total = vals[-2], vals[-1]
    elif mode == "unit": unit = vals[-1]; total = round(qty * unit, 2) if unit is not None else None; note = "Line total derived: quantity × unit price"
    elif mode in ("total", "two"): total = vals[-1]; unit = round(total / qty, 2) if total is not None and qty else None; note = "Unit price derived: line total ÷ quantity"
    elif qty == 1: unit = total = vals[-1]
    else: total = vals[-1]; status = "uncertain"; note = "Single price column: unit price or line total is unclear"
    if None in (unit, total) and status == "valid": status, note = "uncertain", "Amount could not be read"
    elif mode == "two" and len(vals) >= 2 and abs(qty * unit - total) > 0.02: status, note = "uncertain", "Quantity × unit price does not equal line total"
    return {"description": desc[:200], "quantity": qty, "unit_price": unit, "line_total": total, "currency": currency, "details": details,
            "raw": {"quantity": qty_raw, "prices": [m.strip() for m in monies]}, "validation_status": status, "validation_note": note, "source_page": page_no, "source_excerpt": excerpt[:240]}


SINGLE = re.compile(r"^\s*(?P<desc>[^\W\d_].*?)\s+(?P<qty>\d+(?:[.,]\d+)?)\s*(?:x|×|@|pcs|units?|ea|stk|pz|個|件)?\s+(?P<unit>" + MT + r")\s+(?P<total>" + MT + r")\s*$", I)
QTY_MONEY = re.compile(r"^\s*(?P<qty>\d+(?:[.,]\d+)?)\s*(?:x|×|pcs|units?)?\s+(?P<m1>" + MT + r")(?:\s+(?P<m2>" + MT + r"))?\s*$", I)
DESC_QTY_MONEY = re.compile(r"^\s*(?P<desc>[^\W\d_].*?)\s+(?P<qty>\d+(?:[.,]\d+)?)\s+(?P<m1>" + MT + r")(?:\s+(?P<m2>" + MT + r"))?\s*$", I)
H = {k: re.compile(fd.alt(v), I) for k, v in {"desc": fd.ITEM_HEADER_DESC, "qty": fd.ITEM_HEADER_QTY, "unit": fd.ITEM_HEADER_UNIT, "total": fd.ITEM_HEADER_TOTAL, "price": fd.ITEM_HEADER_PRICE}.items()}
ITEM_LABEL = {k: re.compile(r"^\s*" + fd.alt(v) + r"\s*[:：]\s*(?P<v>.+)$", I) for k, v in fd.ITEM_LABELS.items()}


def marked(token: str, zero_dec: bool) -> bool:
    return zero_dec or bool(HAS_MARK.search(token))


def single_line_items(lines, page_no, ctx):
    out = []
    for line in lines:
        m = SINGLE.match(line)
        if m and marked(m.group("unit"), ctx[2]) and marked(m.group("total"), ctx[2]):
            item = make_item(m.group("desc"), m.group("qty"), [m.group("unit"), m.group("total")], "two", [], page_no, line.strip(), *ctx)
            if item: out.append(item)
    return out


def labelled_items(lines, page_no, ctx):
    out, cur = [], None
    def close():
        if cur and cur.get("quantity") and (cur.get("unit_price") or cur.get("line_total")):
            monies = [cur[k] for k in ("unit_price", "line_total") if cur.get(k)]
            mode = "two" if len(monies) == 2 else "unit" if cur.get("unit_price") else "total"
            item = make_item(cur["description"], cur["quantity"], monies, mode, [], page_no, " | ".join(cur["lines"]), *ctx)
            if item: out.append(item)
    for line in lines:
        if SUMMARY_RE.match(line) and not ITEM_LABEL["line_total"].match(line):
            close(); cur = None; continue
        for key, rx in ITEM_LABEL.items():
            m = rx.match(line)
            if not m: continue
            if key == "description": close(); cur = {"description": m.group("v").strip(), "lines": [line.strip()]}
            elif cur is not None:
                v = m.group("v").strip()
                if key == "quantity":
                    q = re.match(r"\d+(?:[.,]\d+)?", v)
                    if q: cur["quantity"] = q.group(0)
                else: cur[key] = v
                cur["lines"].append(line.strip())
            break
    close()
    return out


def table_items(lines, page_no, ctx):
    out = []
    for h in range(len(lines)):
        head = " ".join(lines[h:h + 3]).lower()
        if not (H["desc"].search(lines[h]) and H["qty"].search(head)): continue
        span = 1 + sum(1 for k in range(h + 1, min(h + 3, len(lines))) if len(lines[k].split()) <= 3 and any(H[x].fullmatch(lines[k].strip()) for x in H))
        has_unit, has_total = bool(H["unit"].search(head)), bool(H["total"].search(head))
        mode = "two" if has_unit and has_total else "total" if has_total else "unit" if has_unit else "price"
        need = 2 if mode == "two" else 1
        st = {"desc": [], "details": [], "qty": None, "monies": [], "lines": []}
        def finish():
            if st["desc"] and st["qty"] and st["monies"]:
                item = make_item(" ".join(st["desc"]), st["qty"], st["monies"], mode, st["details"], page_no, " | ".join(st["lines"]), *ctx)
                if item: out.append(item)
            st.update(desc=[], details=[], qty=None, monies=[], lines=[])
        for line in lines[h + span:]:
            s = line.strip()
            if not s: continue
            if SUMMARY_RE.match(s) and not st["desc"]: break
            if SUMMARY_RE.match(s): finish(); break
            m = QTY_MONEY.match(s)
            if m and st["desc"] and marked(m.group("m1"), ctx[2]):
                st["qty"] = m.group("qty"); st["monies"] = [x for x in (m.group("m1"), m.group("m2")) if x]; st["lines"].append(s); finish(); continue
            m = DESC_QTY_MONEY.match(s)
            if m and marked(m.group("m1"), ctx[2]):
                finish(); st.update(desc=[m.group("desc")], qty=m.group("qty"), monies=[x for x in (m.group("m1"), m.group("m2")) if x], lines=[s]); finish(); continue
            if re.fullmatch(r"\d+(?:[.,]\d+)?", s) and st["desc"] and st["qty"] is None: st["qty"] = s; st["lines"].append(s); continue
            if re.fullmatch(MT, s) and st["qty"] is not None and marked(s, ctx[2]):
                st["monies"].append(s); st["lines"].append(s)
                if len(st["monies"]) >= need: finish()
                continue
            if fd.ITEM_META.match(s) and st["desc"]: st["details"].append(s); st["lines"].append(s); continue
            if st["qty"] is not None or st["details"]: finish()
            st["desc"].append(s); st["lines"].append(s)
        if out: return out
    return out


def extract_line_items(pages: list[str], currency: Optional[str] = None, style: Optional[str] = None, zero_dec: bool = False) -> list[dict]:
    items = []
    ctx = (currency, style, zero_dec)
    for index, page in enumerate(pages):
        lines = page.splitlines()
        found = single_line_items(lines, index + 1, ctx) or labelled_items(lines, index + 1, ctx) or table_items(lines, index + 1, ctx)
        items += found
    for n, item in enumerate(items, 1): item["line_number"] = n
    return items
