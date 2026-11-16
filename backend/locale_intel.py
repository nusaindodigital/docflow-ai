# Locale intelligence: number/decimal parsing, date parsing, currency recognition and country hints (evidence-based, never guesses).
import re
from datetime import date
from typing import Optional

DIGIT_MAP = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹０１２３４５６７８９", "012345678901234567890123456789")
SPACES = re.compile(r"[\u00a0\u202f\u2007\u2009\u200a\u3000]")


def to_ascii_digits(text: str) -> str:
    return SPACES.sub(" ", text.translate(DIGIT_MAP).replace("٫", ".").replace("٬", ",").replace("\u2212", "-").replace("\u2013", "-"))


SYM = r"(?:US\$|USD\$|CA\$|C\$|A\$|AU\$|S\$|SG\$|HK\$|NZ\$|MX\$|R\$|Rp\.?|RM|CHF|zł|kr\.?|[$€£¥₹₩₫฿₱₽₺₪円元]|د\.إ|ر\.س|﷼)"
SEP = "[.,٫٬]"
NUM = r"\d{1,3}(?:['’]\d{3})+(?:\.\d+)?(?![\d.,])|\d{1,3}(?: \d{3})+,\d+(?![\d.,])|\d{1,3}(?: \d{3}){2,}(?![\d.,])|\d+(?:" + SEP + r"\d+)*"
TOKEN = re.compile(r"(?P<open>\()?[ \t]*(?P<sign>-)?[ \t]*(?P<pre>" + SYM + r")?[ \t]?(?P<sign2>-)?(?P<num>" + NUM + r")(?P<post>[ \t]?" + SYM + r")?(?P<close>[ \t]*\))?(?P<trail>-(?!\d))?(?![ \t]*%)")
ZERO_DECIMAL = {"JPY", "KRW", "VND", "IDR", "CLP", "HUF"}
ZERO_DECIMAL_HINT = re.compile(r"Rp|₩|₫|円|원|\b(?:IDR|JPY|KRW|VND)\b")


def _groups_ok(groups: list[str]) -> bool:
    if not groups[0] or len(groups[0]) > 3 or any(not g.isdigit() for g in groups): return False
    rest = groups[1:]
    return all(len(g) == 3 for g in rest) or (len(rest[-1]) == 3 and all(len(g) == 2 for g in rest[:-1]))


def parse_number(token: str, style: Optional[str] = None, zero_decimals: bool = False) -> tuple[Optional[float], Optional[str]]:
    """style: 'point' (1,234.56) or 'comma' (1.234,56) evidence from the same document; None when unknown."""
    spaced = bool(re.search(r"[ '’]", token))
    t = re.sub(r"[ '’]", "", token)
    seps = [c for c in t if c in ".,"]
    if not seps: return float(t), None
    last = max(t.rfind("."), t.rfind(",")); dec = t[last]; head, frac = t[:last], t[last + 1:]
    if len(set(seps)) == 2:
        thousands = "," if dec == "." else "."
        if dec in head or not _groups_ok(head.split(thousands)): return None, f"Unusual digit grouping in '{token}'"
        return float(head.replace(thousands, "") + "." + frac), None
    if len(seps) > 1:
        if not _groups_ok(t.split(dec)): return None, f"Unusual digit grouping in '{token}'"
        return float(t.replace(dec, "")), None
    if len(frac) != 3 or spaced: return float(head + "." + frac), None
    if zero_decimals or (style == "point" and dec == ",") or (style == "comma" and dec == "."): return float(head + frac), None
    if (style == "point" and dec == ".") or (style == "comma" and dec == ","): return float(head + "." + frac), None
    return None, f"Ambiguous separator in '{token}': could be thousands or decimals"


def amount_tokens(raw: str):
    return [m for m in TOKEN.finditer(to_ascii_digits(raw)) if m.group("num")]


def parse_amount_ex(raw: str, style: Optional[str] = None, zero_decimals: Optional[bool] = None) -> tuple[Optional[float], Optional[str], Optional[str]]:
    """Returns (value, note, matched_text). Prefers the first token that carries a currency mark or decimals."""
    tokens = amount_tokens(raw)
    if not tokens: return None, "No numeric amount found", None
    m = next((t for t in tokens if t.group("pre") or t.group("post") or re.search(r"[.,]\d{1,2}$", t.group("num"))), tokens[0])
    if zero_decimals is None: zero_decimals = bool(ZERO_DECIMAL_HINT.search(m.group(0)) or ZERO_DECIMAL_HINT.search(raw))
    value, note = parse_number(m.group("num"), style, zero_decimals)
    if value is None: return None, note, m.group(0).strip()
    negative = (m.group("open") and m.group("close")) or m.group("sign") or m.group("sign2") or m.group("trail")
    return round(-value if negative else value, 2), None, m.group(0).strip()


def detect_number_style(text: str) -> Optional[str]:
    t = to_ascii_digits(text)
    point = len(re.findall(r"\d,\d{3}\.\d{2}(?!\d)", t)) + len(re.findall(r"(?<![\d.,])\d+\.\d{2}(?![\d.,%])", t))
    comma = len(re.findall(r"\d\.\d{3},\d{2}(?!\d)", t)) + len(re.findall(r"(?<![\d.,])\d+,\d{2}(?![\d.,%])", t))
    return "point" if point and not comma else "comma" if comma and not point else None


MONTHS = {}
for _n, _names in enumerate([
    "january jan januar janvier janv enero ene janeiro gennaio januari январь styczeń ocak",
    "february feb februar février fevrier févr fevr febrero febr fevereiro fev febbraio februari pebruari",
    "march mar märz maerz mär mars marzo março marco maart maret mac",
    "april apr avril avr abril abr aprile",
    "may mai mayo maio maggio mei",
    "june jun juni juin junio junho giugno",
    "july jul juli juillet juil julio julho luglio",
    "august aug août aout agosto ago augustus agustus agu ogos",
    "september sep sept septembre septiembre setiembre setembro set settembre",
    "october oct oktober okt octobre octubre outubro out ottobre",
    "november nov novembre noviembre novembro",
    "december dec dezember dez décembre decembre déc diciembre dic dezembro dicembre desember des disember"], 1):
    for _w in _names.split(): MONTHS.setdefault(_w, _n)

DATE_VALUE = (r"(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日?|\d{4}\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일?"
              r"|[^\W\d_]{3,10}\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}|\d{1,2}(?:st|nd|rd|th|er)?\.?\s+(?:de\s+)?[^\W\d_]{3,10}\.?,?\s+(?:de\s+)?\d{4})")


def _iso(y: int, m: int, d: int) -> tuple[Optional[str], Optional[str]]:
    try: return date(y, m, d).isoformat(), None
    except ValueError: return None, "Date is not a valid calendar date"


def parse_date(raw: str, order: Optional[str] = None) -> tuple[str, Optional[str]]:
    """order: 'DMY' or 'MDY' from document/country evidence. Returns (iso_or_raw, note); note None means valid."""
    text = to_ascii_digits(raw).strip()
    m = re.fullmatch(r"(\d{4})\s*(?:[-/.]|年|년)\s*(\d{1,2})\s*(?:[-/.]|月|월)\s*(\d{1,2})\s*(?:日|일)?", text)
    if m:
        value, note = _iso(int(m[1]), int(m[2]), int(m[3])); return (value, None) if value else (raw, note)
    m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", text)
    if m:
        a, b, year = int(m[1]), int(m[2]), int(m[3]); year = year + 2000 if year < 100 else year
        if a > 12 and b <= 12: day, month = a, b
        elif b > 12 and a <= 12: month, day = a, b
        elif a == b: day = month = a
        elif order == "DMY": day, month = a, b
        elif order == "MDY": month, day = a, b
        else: return raw, "Ambiguous day/month order"
        value, note = _iso(year, month, day); return (value, None) if value else (raw, note)
    words = re.findall(r"[^\W\d_]+\.?|\d+", text.lower())
    month = next((MONTHS[w.rstrip(".")] for w in words if w.rstrip(".") in MONTHS), None)
    nums = [int(w) for w in words if w.isdigit()]
    years = [n for n in nums if n >= 1000]; days = [n for n in nums if n < 100]
    if month and len(years) == 1 and len(days) == 1:
        value, note = _iso(years[0], month, days[0]); return (value, None) if value else (raw, note)
    return raw, "Date format not recognised"


def infer_date_order(text: str, country: Optional[dict]) -> tuple[Optional[str], Optional[str]]:
    dmy = mdy = False
    for a, b in re.findall(r"(?<![\d.])(\d{1,2})[-/.](\d{1,2})[-/.]\d{2,4}(?![\d])", to_ascii_digits(text)):
        a, b = int(a), int(b)
        if a > 12 and b <= 12: dmy = True
        if b > 12 and a <= 12: mdy = True
    if dmy != mdy: return ("DMY" if dmy else "MDY"), "another unambiguous date in this document"
    if country and country.get("date_order"): return country["date_order"], f"country evidence ({country['country_name']})"
    return None, None


# Country profiles are parsing hints, never absolute rules.
COUNTRIES = {
    "US": ("United States", ["united states", "usa", "u.s.a."], [r"\bEIN\b"], "USD", "MDY", "point"),
    "GB": ("United Kingdom", ["united kingdom", "england", "scotland", "wales"], [r"\bVAT\s*Reg", r"\bGB\s?\d{9}\b"], "GBP", "DMY", "point"),
    "DE": ("Germany", ["germany", "deutschland"], [r"\bUSt-?IdNr", r"\bDE\s?\d{9}\b", r"\bSteuernummer\b"], None, "DMY", "comma"),
    "FR": ("France", ["france"], [r"\bSIRE[NT]\b", r"\bFR\s?\w{2}\s?\d{9}\b"], None, "DMY", "comma"),
    "ES": ("Spain", ["spain", "españa"], [r"\bCIF\b", r"\bNIF\b"], None, "DMY", "comma"),
    "IT": ("Italy", ["italy", "italia"], [r"\bP\.?\s?IVA\b", r"\bPartita IVA\b"], None, "DMY", "comma"),
    "NL": ("Netherlands", ["netherlands", "nederland"], [r"\bBTW-?nummer\b", r"\bKvK\b"], None, "DMY", "comma"),
    "ID": ("Indonesia", ["indonesia"], [r"\bNPWP\b", r"\bPKP\b"], "IDR", "DMY", "comma"),
    "IN": ("India", ["india", "भारत", "maharashtra", "karnataka", "tamil nadu", "gujarat", "new delhi", "telangana", "west bengal", "kerala", "uttar pradesh"], [r"\bGSTIN\b", r"\bCGST\b", r"\bSGST\b"], "INR", "DMY", "point"),
    "CN": ("China", ["china", "中国", "中華人民共和國", "中华人民共和国"], [r"统一社会信用代码", r"纳税人识别号", r"增值税"], "CNY", None, "point"),
    "JP": ("Japan", ["japan", "日本", "東京都", "大阪府"], [r"登録番号\s*T\d{13}", r"消費税"], "JPY", None, "point"),
    "KR": ("South Korea", ["south korea", "republic of korea", "대한민국", "한국"], [r"사업자등록번호"], "KRW", None, "point"),
    "SG": ("Singapore", ["singapore"], [r"\bUEN\b", r"\bGST Reg"], "SGD", "DMY", "point"),
    "MY": ("Malaysia", ["malaysia"], [r"\bSST\b", r"\bSSM\b"], "MYR", "DMY", "point"),
    "TH": ("Thailand", ["thailand", "ประเทศไทย"], [r"เลขประจำตัวผู้เสียภาษี"], "THB", "DMY", "point"),
    "VN": ("Vietnam", ["vietnam", "viet nam", "việt nam"], [r"mã số thuế", r"\bGTGT\b"], "VND", "DMY", "comma"),
    "AU": ("Australia", ["australia"], [r"\bABN\b"], "AUD", "DMY", "point"),
    "CA": ("Canada", ["canada"], [r"\bHST\b", r"\bQST\b", r"\bBN\s?\d{9}"], "CAD", None, "point"),
    "BR": ("Brazil", ["brazil", "brasil"], [r"\bCNPJ\b", r"\bCPF\b"], "BRL", "DMY", "comma"),
    "MX": ("Mexico", ["mexico", "méxico"], [r"\bRFC\b", r"\bCFDI\b"], "MXN", "DMY", "point"),
    "AE": ("United Arab Emirates", ["united arab emirates", "uae", "dubai", "abu dhabi", "الإمارات"], [r"\bTRN\b"], "AED", "DMY", "point"),
    "SA": ("Saudi Arabia", ["saudi arabia", "kingdom of saudi arabia", "riyadh", "jeddah", "السعودية"], [r"الرقم الضريبي"], "SAR", "DMY", "point"),
    "IL": ("Israel", ["israel", "ישראל", "tel aviv"], [r"עוסק מורשה"], "ILS", "DMY", "point"),
}


def detect_country(text: str) -> dict:
    lowered = text.lower(); scores = {}
    for code, (name, names, ids, currency, order, decimal) in COUNTRIES.items():
        ev = [f"name '{n}'" for n in names if (re.search(r"(?<![^\W_])" + re.escape(n) + r"(?![^\W_])", lowered) if n.isascii() else n in lowered)]
        ev += [f"identifier '{re.search(p, text).group(0)}'" for p in ids if re.search(p, text)]
        if currency and re.search(r"\b" + currency + r"\b", text): ev.append(f"currency code {currency}")
        if ev: scores[code] = ev
    ranked = sorted(scores.items(), key=lambda kv: len(kv[1]), reverse=True)
    if not ranked or (len(ranked) > 1 and len(ranked[0][1]) == len(ranked[1][1])):
        return {"country": None, "country_name": None, "evidence": [f"{c}: {', '.join(e)}" for c, e in ranked], "date_order": None, "number_style": None}
    code, ev = ranked[0]; name, _, _, currency, order, decimal = COUNTRIES[code]
    return {"country": code, "country_name": name, "evidence": ev, "date_order": order, "number_style": decimal, "default_currency": currency}


ISO = "USD|CAD|MXN|EUR|GBP|CHF|SEK|NOK|DKK|PLN|RUB|IDR|INR|CNY|RMB|JPY|KRW|SGD|MYR|THB|VND|PHP|HKD|AED|SAR|TRY|AUD|NZD|BRL|ZAR|ILS"
UNIQUE_SYMBOLS = [(r"US\$|USD\$", "USD"), (r"CA\$|C\$", "CAD"), (r"AU\$|A\$", "AUD"), (r"SG\$|S\$", "SGD"), (r"HK\$", "HKD"), (r"NZ\$", "NZD"), (r"MX\$", "MXN"), (r"R\$", "BRL"),
                  (r"₹", "INR"), (r"€", "EUR"), (r"£", "GBP"), (r"₩", "KRW"), (r"₫", "VND"), (r"฿", "THB"), (r"₱", "PHP"), (r"₽", "RUB"), (r"₺", "TRY"), (r"zł", "PLN"),
                  (r"(?<![A-Za-z])Rp\.?\s?\d", "IDR"), (r"(?<![A-Za-z])RM\s?\d", "MYR"), (r"円", "JPY"), (r"人民币|元", "CNY"), (r"د\.إ", "AED"), (r"ر\.س|﷼", "SAR"), (r"₪", "ILS"),
                  (r"(?i)\brupiah\b", "IDR"), (r"(?i)\bringgit\b", "MYR"), (r"(?i)\bbaht\b", "THB"), (r"(?i)\b(?:yuan|renminbi)\b", "CNY"), (r"(?i)\byen\b", "JPY"),
                  (r"(?i)\beuros?\b", "EUR"), (r"(?i)\breais\b", "BRL"), (r"(?i)\bshekels?\b", "ILS"), (r"(?i)\bdirhams?\b|درهم", "AED")]
SHARED_SYMBOLS = [(r"(?<![A-Za-z$])\$", "$", ["USD", "CAD", "AUD", "SGD", "HKD", "NZD", "MXN"]), (r"¥|￥", "¥", ["JPY", "CNY"]), (r"(?<![A-Za-z])kr\.?(?![A-Za-z])", "kr", ["SEK", "NOK", "DKK"]),
                  (r"(?i)\brupees?\b|\bRs\.?(?=\s?\d)", "Rs", ["INR", "PKR", "LKR", "NPR"]), (r"(?i)\bdollars?\b", "dollar", ["USD", "CAD", "AUD", "SGD", "HKD", "NZD"]),
                  (r"(?i)\briyals?\b|ريال", "riyal", ["SAR", "QAR", "OMR"]), (r"(?i)\bpesos?\b", "peso", ["MXN", "PHP"])]


def detect_currency(text: str, locale: dict) -> Optional[dict]:
    """Returns {raw, value, note, pos}; note set when the value needs review."""
    codes = {}
    for m in re.finditer(r"\b(" + ISO + r")\b", text): codes.setdefault("CNY" if m[1] == "RMB" else m[1], m)
    symbols = {}
    for pattern, code in UNIQUE_SYMBOLS:
        m = re.search(pattern, text)
        if m: symbols.setdefault(code, m)
    shared = [(m, label, options) for pattern, label, options in SHARED_SYMBOLS if (m := re.search(pattern, text))]
    if not codes and len(symbols) == 1 and shared and all(next(iter(symbols)) in o for _, _, o in shared):
        code, m = next(iter(symbols.items()))
        return {"raw": shared[0][0][0], "value": code, "pos": shared[0][0].start(), "note": None, "info": f"'{shared[0][1]}' resolved to {code} by '{m[0].strip()}' in the document"}
    if len(codes) == 1:
        code, m = next(iter(codes.items()))
        conflict = [c for c in symbols if c != code]
        return {"raw": m[0], "value": code, "pos": m.start(), "note": f"Currency code {code} conflicts with symbol for {', '.join(conflict)}" if conflict else None}
    if len(codes) > 1:
        m = min(codes.values(), key=lambda x: x.start())
        return {"raw": m[0], "value": m[1], "pos": m.start(), "note": f"Several currency codes found ({', '.join(sorted(codes))})"}
    if len(symbols) == 1 and not shared:
        code, m = next(iter(symbols.items()))
        return {"raw": m[0].rstrip("0123456789 ."), "value": code, "pos": m.start(), "note": None}
    if len(symbols) > 1:
        m = min(symbols.values(), key=lambda x: x.start())
        return {"raw": m[0], "value": None, "pos": m.start(), "note": f"Several currency symbols found ({', '.join(sorted(symbols))})"}
    if shared:
        m, label, options = shared[0]
        if label == "¥" and re.search(r"[\u3040-\u30ff]", text): return {"raw": label, "value": "JPY", "pos": m.start(), "note": None}
        country_currency = locale.get("default_currency")
        if country_currency in options: return {"raw": label, "value": country_currency, "pos": m.start(), "note": None, "info": f"'{label}' resolved to {country_currency} from {locale['country_name']} evidence"}
        return {"raw": label, "value": None, "pos": m.start(), "note": f"'{label}' is used by several currencies ({', '.join(options)}); no country evidence"}
    return None
