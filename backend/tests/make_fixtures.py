"""Generates mixed-batch PDF fixtures into /app/backend/tests/fixtures."""
import io
import zipfile
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

OUT = Path(__file__).parent / "fixtures"


def pdf(lines: list[str], draw_text: bool = True) -> bytes:
    buf = io.BytesIO(); c = canvas.Canvas(buf, pagesize=A4); y = 800
    if draw_text:
        for line in lines:
            c.drawString(50, y, line); y -= 18
    else:
        c.rect(50, 500, 300, 200, fill=1)
    c.save(); return buf.getvalue()


INVOICE_OK = ["INVOICE", "Vendor: Northwind Traders Ltd", "Invoice Number: INV-2026-0042", "Invoice Date: 2026-05-14", "Due Date: 2026-06-13", "Currency: EUR", "",
              "Description Qty Unit Total", "Paper A4 boxes 10 12.50 125.00", "Toner cartridge 2 37.50 75.00", "", "Subtotal: 200.00", "Tax (20%): 40.00", "Total: 240.00"]
INVOICE_PARTIAL = ["INVOICE", "Supplier: Blue Harbor Logistics", "Invoice Date: 14/05/2026", "Freight handling 1 310.00 310.00", "Subtotal: 310.00", "Tax: 31.00", "Total: 350.00"]
RECEIPT_OK = ["RECEIPT", "Merchant: Corner Cafe", "Date: June 3, 2026", "Total: 18.40 USD"]
LETTER = ["Dear team,", "Please find our quarterly update attached.", "Regards, Operations"]


def main():
    OUT.mkdir(exist_ok=True)
    files = {"invoice_success.pdf": pdf(INVOICE_OK), "invoice_partial.pdf": pdf(INVOICE_PARTIAL), "receipt_success.pdf": pdf(RECEIPT_OK), "letter_unrecognized.pdf": pdf(LETTER), "scanned_no_text.pdf": pdf([], draw_text=False)}
    for name, data in files.items(): (OUT / name).write_bytes(data)
    (OUT / "corrupt.pdf").write_bytes(b"%PDF-1.4 this is not really a pdf")
    (OUT / "photo.jpg").write_bytes(b"\xff\xd8\xff\xe0fakejpegbytes")
    with zipfile.ZipFile(OUT / "mixed_batch.zip", "w") as zf:
        zf.writestr("march/invoice_success.pdf", files["invoice_success.pdf"])
        zf.writestr("march/receipts/receipt_success.pdf", files["receipt_success.pdf"])
        zf.writestr("april/invoice_partial.pdf", files["invoice_partial.pdf"])
        zf.writestr("april/notes.txt", b"plain text note")
    print("fixtures written to", OUT)


if __name__ == "__main__":
    main()
