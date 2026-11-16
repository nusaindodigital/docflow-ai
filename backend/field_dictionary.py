# Multilingual invoice label dictionary. Extend a list to support new wording; the engine builds its regexes from these lists.
import re

VENDOR = ["sold by", "seller", "supplier", "vendor", "merchant", "billed by", "issued by", "from",
          "vendeur", "fournisseur", "émetteur", "verkäufer", "lieferant", "rechnungssteller", "proveedor", "vendedor", "emisor",
          "fornecedor", "emitente", "fornitore", "venditore", "cedente", "leverancier", "verkoper", "penjual", "pemasok", "diterbitkan oleh",
          "продавец", "поставщик", "sprzedawca", "dostawca", "satıcı", "tedarikçi", "ผู้ขาย", "nhà cung cấp", "người bán", "विक्रेता",
          "供应商", "销售方", "卖方", "供應商", "銷售方", "販売者", "発行者", "공급자", "판매자", "المورد", "البائع", "فروشنده", "ספק", "מוכר"]
VENDOR_COLON_ONLY = {"from"}
VENDOR_NOT_BEFORE = {"ship", "shipped", "shipping", "bill", "billing", "deliver", "delivery", "return"}

DOCUMENT_NUMBER = ["invoice number", "invoice no", "invoice #", "invoice nr", "inv no", "inv #", "receipt number", "receipt no", "bill no", "bill number",
                   "rechnungsnummer", "rechnungs-nr", "rechnung nr", "numéro de facture", "n° de facture", "facture n°", "número de factura", "factura n°", "factura no",
                   "número da fatura", "fatura n°", "nota fiscal n°", "numero fattura", "fattura n", "factuurnummer", "factuur nr", "nomor faktur", "no. faktur", "no faktur",
                   "nomor invoice", "no. invoice", "номер счета", "numer faktury", "fatura no", "请求書番号", "請求書番号", "請求番号", "发票号码", "發票號碼", "发票号", "인보이스 번호",
                   "송장 번호", "청구서 번호", "رقم الفاتورة", "شماره فاکتور", "מספר חשבונית", "חשבונית מספר", "เลขที่ใบแจ้งหนี้", "số hóa đơn"]

DATE_TYPES = {
    "invoice_date": ["invoice date", "date of invoice", "issue date", "date of issue", "issued on", "bill date", "billing date", "receipt date", "transaction date", "purchase date",
                     "rechnungsdatum", "ausstellungsdatum", "date de facture", "date de facturation", "date d'émission", "fecha de factura", "fecha de emisión", "data da fatura",
                     "data de emissão", "data fattura", "data di emissione", "factuurdatum", "tanggal faktur", "tanggal invoice", "tarikh invois", "дата счета", "data faktury",
                     "fatura tarihi", "請求日", "発行日", "开票日期", "開票日期", "发票日期", "찭구일", "발행일", "تاريخ الفاتورة", "تاريخ الإصدار", "תאריך חשבונית", "תאריך הפקה", "ngày hóa đơn", "วันที่ออกใบแจ้งหนี้"],
    "due_date": ["due date", "payment due", "due by", "due on", "pay by", "fälligkeitsdatum", "fällig am", "zahlbar bis", "date d'échéance", "échéance", "fecha de vencimiento",
                 "vencimiento", "data de vencimento", "vencimento", "data di scadenza", "scadenza", "vervaldatum", "jatuh tempo", "tanggal jatuh tempo", "tarikh akhir",
                 "срок оплаты", "termin płatności", "vade tarihi", "支払期限", "お支払期限", "到期日", "付款期限", "납기일", "지급기한", "تاريخ الاستحقاق", "תאריך תשלום", "לתשלום עד", "hạn thanh toán"],
    "order_date": ["order date", "date of order", "date ordered", "bestelldatum", "date de commande", "fecha de pedido", "data do pedido", "data dell'ordine", "besteldatum",
                   "tanggal pesanan", "tanggal order", "注文日", "订单日期", "訂單日期", "주문일", "تاريخ الطلب"],
    "payment_date": ["payment date", "paid on", "date paid", "zahlungsdatum", "bezahlt am", "date de paiement", "fecha de pago", "data de pagamento", "data di pagamento",
                     "betaaldatum", "tanggal pembayaran", "支払日", "付款日期", "결제일", "تاريخ الدفع"],
    "delivery_date": ["delivery date", "ship date", "shipping date", "lieferdatum", "date de livraison", "fecha de entrega", "data de entrega", "tanggal pengiriman", "納品日", "交货日期"],
    "date": ["date", "datum", "fecha", "data", "tanggal", "tarikh", "дата", "tarih", "日付", "日期", "날짜", "التاريخ", "تاريخ", "תאריך", "ngày", "วันที่"],
}

SUBTOTAL = ["subtotal", "sub-total", "sub total", "net amount", "net total", "total excl. tax", "total excl. vat", "total before tax", "zwischensumme", "nettobetrag", "summe netto",
            "netto", "sous-total", "total ht", "montant ht", "base imponible", "subtotal sin iva", "imponibile", "subtotaal", "totaal excl. btw", "jumlah sebelum pajak",
            "промежуточный итог", "suma netto", "ara toplam", "小計", "小计", "소계", "المجموع الفرعي", "סכום ביניים", "לפני מע\"מ", "tạm tính", "ยอดรวมก่อนภาษี"]
TOTAL_STRONG = ["grand total", "invoice total", "total due", "amount due", "balance due", "total amount", "total payable", "amount payable", "total to pay", "total incl. tax",
                "total incl. vat", "gesamtbetrag", "rechnungsbetrag", "gesamtsumme", "endbetrag", "montant total", "total ttc", "net à payer", "importe total", "total a pagar",
                "valor total", "total a pagar", "importo totale", "totale fattura", "totaalbedrag", "te betalen", "total tagihan", "jumlah total", "total pembayaran",
                "итого к оплате", "do zapłaty", "genel toplam", "合計金額", "ご請求金額", "請求金額", "总计", "總計", "合计", "價稅合計", "价税合计", "합계 금액", "총액",
                "المبلغ الإجمالي", "الإجمالي", "סה\"כ לתשלום", "סה\"כ", "סה״כ", "tổng cộng", "ยอดรวมทั้งสิ้น"]
TOTAL_PLAIN = ["total", "gesamt", "totale", "totaal", "итого", "suma", "toplam", "合計", "합계", "जोड़"]
TOTAL_NOT_AFTER = {"line", "item", "sub", "row", "position", "unit", "article", "sous"}
TOTAL_NOT_BEFORE = re.compile(r"^\s*(?:excl|net\b|ht\b|before|exkl|netto|ohne|sin|sem|senza|items?\b|qty|quantity|tax\b|vat\b|gst\b|weight|pages?\b|discount|savings)", re.IGNORECASE)
SHIPPING = ["shipping & handling", "shipping and handling", "shipping", "delivery charge", "delivery", "freight", "postage", "carriage", "versandkosten", "versand", "frais de port",
            "frais de livraison", "livraison", "gastos de envío", "envío", "frete", "spedizione", "verzendkosten", "ongkos kirim", "ongkir", "biaya pengiriman", "pengiriman",
            "доставка", "wysyłka", "kargo", "送料", "运费", "運費", "배송비", "الشحن", "phí vận chuyển", "ค่าจัดส่ง"]
DISCOUNT = ["discount", "rabatt", "nachlass", "remise", "réduction", "descuento", "desconto", "sconto", "korting", "diskon", "potongan", "скидка", "rabat", "indirim",
            "割引", "值引", "折扣", "할인", "خصم", "giảm giá", "ส่วนลด"]

# Specific tax terms first; generic "tax" words are only kept when they are not an aggregate of the specific ones.
TAX_TERMS = ["CGST", "SGST", "UTGST", "IGST", "GST", "HST", "PST", "QST", "VAT", "MwSt", "USt", "Umsatzsteuer", "Mehrwertsteuer", "TVA", "IVA", "BTW", "PPN", "PPh",
             "SST", "KDV", "ICMS", "ISS", "НДС", "Sales Tax", "Total Tax", "Tax Total", "Tax", "消费税", "消費税", "增值税", "税額", "税额", "부가세", "부가가치세", "ضريبة القيمة المضافة",
             "ضريبة", "מע\"מ", "מע״מ", "ภาษีมูลค่าเพิ่ม", "thuế GTGT", "VAT (GTGT)"]
TAX_NOT_BEFORE = re.compile(r"^(?:[ \t]*[-.]?[ \t]*(?:in\b|id\b|idnr|no\b|no\.|nr\b|number|num\b|reg|registration|code|invoice|rate|exempt|payer|#|identification|amount\s+in\s+words))", re.IGNORECASE)
INCLUSIVE = ["includes", "including", "included", "incl.", "incl", "inclusive", "inkl.", "inkl", "enthalten", "dont", "ttc", "incluye", "incluido", "inclui", "incluso", "inclusa",
             "termasuk", "sudah termasuk", "含", "税込", "込"]

ITEM_HEADER_DESC = ["product", "description", "item", "items", "article", "artikel", "bezeichnung", "beschreibung", "leistung", "désignation", "produit", "descripción", "concepto",
                    "producto", "produto", "descrição", "prodotto", "descrizione", "omschrijving", "nama barang", "barang", "deskripsi", "keterangan", "produk", "наименование",
                    "товар", "opis", "ürün", "açıklama", "品名", "商品", "项目", "品目", "摘要", "名称", "名稱", "내역", "품목", "الوصف", "المنتج", "תיאור", "mô tả", "รายการ"]
ITEM_HEADER_QTY = ["qty", "quantity", "menge", "anzahl", "quantité", "qté", "cantidad", "cant.", "quantidade", "qtd", "quantità", "qtà", "aantal", "kuantitas", "banyaknya",
                   "кол-во", "количество", "ilość", "miktar", "数量", "數量", "수량", "الكمية", "כמות", "số lượng", "จำนวน"]
ITEM_HEADER_UNIT = ["unit price", "price per unit", "unit cost", "rate", "each", "einzelpreis", "prix unitaire", "p.u.", "precio unitario", "preço unitário", "prezzo unitario",
                    "stuksprijs", "harga satuan", "цена", "cena jedn", "birim fiyat", "単価", "单价", "單價", "단가", "سعر الوحدة", "đơn giá"]
ITEM_HEADER_TOTAL = ["line total", "amount", "total", "betrag", "gesamtpreis", "montant", "importe", "valor", "importo", "bedrag", "jumlah harga", "total harga", "сумма",
                     "wartość", "tutar", "金額", "金额", "금액", "المبلغ", "thành tiền"]
ITEM_HEADER_PRICE = ["price", "preis", "prix", "precio", "preço", "prezzo", "prijs", "harga", "fiyat", "価格", "价格", "가격", "السعر", "giá"]
ITEM_META = re.compile(r"^\s*(?:sku|hsn(?:\s*code)?|sac(?:\s*code)?|item\s*code|product\s*code|code|art(?:ikel)?[.\-\s]*nr\.?|ref(?:erence)?|ean|upc|part\s*(?:no|number)|kode|batch|serial)\s*[:#.]", re.IGNORECASE)

ITEM_LABELS = {
    "description": ["product", "item", "description", "artikel", "bezeichnung", "produit", "désignation", "producto", "produto", "prodotto", "barang", "produk", "商品", "品名", "품목"],
    "quantity": ["quantity", "qty", "menge", "anzahl", "quantité", "cantidad", "quantidade", "quantità", "aantal", "kuantitas", "数量", "수량"],
    "unit_price": ["unit price", "price per unit", "price", "rate", "einzelpreis", "prix unitaire", "precio unitario", "preço unitário", "prezzo unitario", "harga satuan", "単価", "单价", "단가"],
    "line_total": ["line total", "item total", "amount", "gesamtpreis", "montant", "importe", "valor", "importo", "jumlah", "金額", "金额", "금액"],
}


def alt(phrases) -> str:
    """Regex alternation; ASCII-edged phrases get word boundaries, CJK/RTL phrases do not."""
    parts = []
    for p in sorted(set(phrases), key=len, reverse=True):
        body = r"\s*".join(re.escape(w) for w in p.split(" "))
        left = r"(?<![^\W_])" if p[0].isascii() and p[0].isalnum() else ""
        right = r"(?![^\W_])" if p[-1].isascii() and p[-1].isalnum() else ""
        parts.append(left + body + right)
    return "(?:" + "|".join(parts) + ")"
