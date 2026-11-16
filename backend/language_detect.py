# Rule-based language detection from the PDF text layer (script ranges + invoice vocabulary). Never guesses on too little text.
import re
from collections import Counter

NAMES = {"en": "English", "id": "Indonesian", "ms": "Malay", "de": "German", "fr": "French", "es": "Spanish", "pt": "Portuguese", "it": "Italian", "nl": "Dutch",
         "pl": "Polish", "tr": "Turkish", "vi": "Vietnamese", "ru": "Russian", "zh-Hans": "Simplified Chinese", "zh-Hant": "Traditional Chinese", "zh": "Chinese",
         "ja": "Japanese", "ko": "Korean", "hi": "Hindi", "bn": "Bengali", "th": "Thai", "ar": "Arabic", "fa": "Persian", "he": "Hebrew"}
RTL = {"ar", "fa", "he"}
SCRIPTS = [("hangul", r"[\uac00-\ud7af\u1100-\u11ff]"), ("kana", r"[\u3040-\u30ff]"), ("han", r"[\u4e00-\u9fff\u3400-\u4dbf]"), ("arabic", r"[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]"),
           ("hebrew", r"[\u0590-\u05ff]"), ("thai", r"[\u0e00-\u0e7f]"), ("devanagari", r"[\u0900-\u097f]"), ("bengali", r"[\u0980-\u09ff]"), ("cyrillic", r"[\u0400-\u04ff]"),
           ("latin", r"[A-Za-z\u00c0-\u024f\u1e00-\u1eff]")]
SIMPLIFIED = set("发货价税总计额单应开购买卖费银门东国来时间电话码项数务这为与业专个书产们优传体价关内写农几则刚别动区华协单卖历压县参发号台叶后吗听员咨响团园围图圆场处备复头实宝审将尔层岁岛币帐带帮广庆库应开张录态总户扩择换据收数无旧显术机杂权条来极标样检汇沟没泽济测涨温湾满灵热爱状独现电画亩签简类纳纸线组细终经结给统继绩续维综编网罗义习书")
TRADITIONAL = set("發貨價稅總計額單應開購買賣費銀門東國來時間電話碼項數務這為與業專個書產們優傳體價關內寫農幾則剛別動區華協單賣歷壓縣參號臺葉後嗎聽員諮響團園圍圖圓場處備複頭實寶審將爾層歲島幣帳帶幫廣慶庫張錄態戶擴擇換據收無舊顯術機雜權條極標樣檢匯溝沒澤濟測漲溫灣滿靈熱愛狀獨現畫畝簽簡類納紙線組細終經結給統繼績續維綜編網羅義習")
VOCAB = {
    "en": "invoice bill to ship from date due total subtotal amount tax quantity qty price description item payment thank you number order customer sold by vendor supplier balance the and of for with",
    "id": "faktur tagihan tanggal jatuh tempo jumlah harga satuan pajak pembeli penjual nomor barang terima kasih pembayaran dan yang untuk dengan kepada alamat rekening ppn npwp kuantitas",
    "ms": "invois tarikh jumlah harga cukai pembeli penjual nombor barang terima kasih bayaran dan yang untuk dengan kepada alamat sst bil kuantiti",
    "de": "rechnung rechnungsnummer rechnungsdatum datum menge einzelpreis gesamtpreis gesamtbetrag zwischensumme mwst ust lieferant kunde zahlbar bis und der die das mit für bitte vielen dank betrag steuernummer bezeichnung",
    "fr": "facture date numéro quantité prix unitaire montant total ttc ht tva sous-total vendeur client échéance et le la les de des pour avec merci paiement désignation qté adresse",
    "es": "factura fecha número cantidad precio unitario importe total iva subtotal proveedor cliente vencimiento y el la los de del para con gracias pago descripción dirección",
    "pt": "fatura nota fiscal data número quantidade preço unitário valor total subtotal fornecedor cliente vencimento emissão e o a os de do da para com obrigado pagamento descrição cnpj",
    "it": "fattura data numero quantità prezzo unitario importo totale iva imponibile fornitore cliente scadenza e il la di del per con grazie pagamento descrizione",
    "nl": "factuur factuurnummer factuurdatum datum aantal prijs bedrag totaal subtotaal btw leverancier klant vervaldatum en de het van voor met bedankt betaling omschrijving",
    "pl": "faktura data numer ilość cena wartość razem suma netto brutto vat sprzedawca nabywca termin płatności i w z do dla dziękujemy",
    "tr": "fatura tarih numara miktar birim fiyat tutar toplam ara kdv satıcı alıcı vade ve ile için teşekkürler ödeme açıklama",
    "vi": "hóa đơn ngày số lượng đơn giá thành tiền tổng cộng thuế gtgt người bán người mua và của cho với cảm ơn thanh toán",
}
VOCAB = {k: set(v.split()) for k, v in VOCAB.items()}
WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)?")


def _latin_scores(text: str) -> Counter:
    words = Counter(w.lower() for w in WORD.findall(text) if re.match(r"[A-Za-z\u00c0-\u024f\u1e00-\u1eff]", w))
    scores = Counter()
    for lang, vocab in VOCAB.items():
        scores[lang] = sum(1 for w in words if w in vocab)
    if re.search(r"[ăơưđĂƠƯĐ]|[\u1ea0-\u1ef9]", text): scores["vi"] += 3
    if re.search(r"[ßäöüÄÖÜ]", text): scores["de"] += 1
    if re.search(r"[łśźżńćęą]", text): scores["pl"] += 2
    if re.search(r"[ğışĞİŞ]", text): scores["tr"] += 2
    if re.search(r"[ãõçÃÕ]", text): scores["pt"] += 1
    return scores


def detect_language(text: str) -> dict:
    counts = {name: len(re.findall(rx, text)) for name, rx in SCRIPTS}
    letters = sum(counts.values())
    result = {"primary": "unknown", "primary_name": None, "confidence": "none", "languages": [], "scripts": {k: v for k, v in counts.items() if v}, "direction": "ltr", "mixed": False, "evidence": []}
    if letters < 20:
        result["evidence"].append(f"Only {letters} letters in the text layer; too little to identify the language")
        return result
    found = []
    if counts["kana"] >= 2: found.append(("ja", counts["kana"] + counts["han"], f"{counts['kana']} kana characters"))
    elif counts["han"] >= 4:
        s = sum(1 for c in text if c in SIMPLIFIED and c not in TRADITIONAL); t = sum(1 for c in text if c in TRADITIONAL and c not in SIMPLIFIED)
        code = "zh-Hans" if s > t else "zh-Hant" if t > s else "zh"
        found.append((code, counts["han"], f"{counts['han']} Han characters ({s} simplified-only, {t} traditional-only)"))
    if counts["hangul"] >= 4: found.append(("ko", counts["hangul"], f"{counts['hangul']} Hangul characters"))
    if counts["arabic"] >= 4:
        persian = len(re.findall(r"[پچژگکی]", text))
        found.append(("fa" if persian >= 3 else "ar", counts["arabic"], f"{counts['arabic']} Arabic-script characters" + (f", {persian} Persian-specific letters" if persian >= 3 else "")))
    for script, code in (("hebrew", "he"), ("thai", "th"), ("devanagari", "hi"), ("bengali", "bn"), ("cyrillic", "ru")):
        if counts[script] >= 4: found.append((code, counts[script], f"{counts[script]} {script} characters"))
    if counts["latin"] >= 10:
        scores = _latin_scores(text)
        ranked = [(k, v) for k, v in scores.most_common() if v]
        if ranked and ranked[0][1] >= 3 and (len(ranked) == 1 or ranked[0][1] > ranked[1][1]):
            found.append((ranked[0][0], counts["latin"], f"{ranked[0][1]} {NAMES[ranked[0][0]]} invoice/common words"))
            for code, score in ranked[1:]:
                if score >= 4 and score >= ranked[0][1] * 0.6 and code not in ("ms", "id"): found.append((code, counts["latin"] // 2, f"{score} {NAMES[code]} words"))
        elif ranked:
            result["evidence"].append("Latin text without a clear language winner: " + ", ".join(f"{NAMES[k]} {v}" for k, v in ranked[:3]))
    if not found:
        result["confidence"] = "low"; return result
    found.sort(key=lambda x: x[1], reverse=True)
    total = sum(f[1] for f in found)
    result["languages"] = [{"code": c, "name": NAMES[c], "share": round(n / total, 2)} for c, n, _ in found]
    result["evidence"] += [e for _, _, e in found]
    primary = found[0][0]
    result.update(primary=primary, primary_name=NAMES[primary], mixed=len(found) > 1, confidence="high" if primary != "zh" and found[0][1] >= 20 else "low")
    rtl = [f for f in found if f[0] in RTL]
    result["direction"] = "rtl" if rtl and primary in RTL and not result["mixed"] else "mixed" if rtl else "ltr"
    return result
