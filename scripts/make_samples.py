"""Create the sample documents and their expected JSON.

All companies are fictional. Because we generate the files, the correct answer
is known, which lets scripts/evaluate.py measure accuracy.

Run: python scripts/make_samples.py
"""

import json
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, LETTER
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from docextract.parsing import gstin_check_digit  # noqa: E402

OUT = ROOT / "samples"
INK = colors.HexColor("#1c2733")


def gstin(first14):
    return first14 + gstin_check_digit(first14)


def items(*rows):
    return [dict(zip(("description", "sku", "quantity", "unit_price", "amount"), r)) for r in rows]


def expect(name, **fields):
    (OUT / "expected" / f"{name}.json").write_text(json.dumps(fields, indent=2, ensure_ascii=False), "utf-8")


def text(c, x, y, s, size=9, bold=False, align="l", color=INK):
    c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
    c.setFillColor(color)
    {"l": c.drawString, "r": c.drawRightString, "c": c.drawCentredString}[align](x, y, s)


def gst_invoice():
    """Layout 1: ruled GST tax invoice, buyer and details side by side."""
    c = canvas.Canvas(str(OUT / "01_gst_tax_invoice.pdf"), pagesize=A4, invariant=1)
    seller, buyer = gstin("29AABCS4821K1Z"), gstin("27AADCM7719Q1Z")
    c.setStrokeColor(INK)
    c.rect(40, 60, 515, 740)
    text(c, 297, 780, "TAX INVOICE", 14, True, "c")
    text(c, 50, 755, "Sahyadri Office Supplies Pvt Ltd", 12, True)
    text(c, 50, 741, "14 Residency Road, Bengaluru 560025")
    text(c, 50, 728, f"GSTIN: {seller}")
    c.line(40, 718, 555, 718)
    text(c, 50, 703, "Bill To:", 9, True)
    text(c, 50, 690, "Meridian Learning Labs")
    text(c, 50, 677, "88 Senapati Bapat Marg, Pune 411016")
    text(c, 50, 664, f"GSTIN: {buyer}")
    for i, (k, v) in enumerate([("Invoice No:", "SOS/25-26/0417"), ("Invoice Date:", "18-Nov-2025"),
                                ("Due Date:", "18-Dec-2025"), ("PO No:", "MLL-PO-2291")]):
        text(c, 350, 703 - 13 * i, k, 9, True)
        text(c, 440, 703 - 13 * i, v)
    c.line(40, 650, 555, 650)
    cols = [(50, "l", "S.No"), (85, "l", "Description"), (330, "r", "HSN"), (385, "r", "Qty"),
            (460, "r", "Rate"), (545, "r", "Amount")]
    for x, a, h in cols:
        text(c, x, 636, h, 9, True, a)
    c.line(40, 629, 555, 629)
    rows = items(("A4 Copier Paper 75 GSM (Ream)", "4802", 40, 285.00, 11400.00),
                 ("Whiteboard Marker, Black (Box of 10)", "9608", 12, 240.00, 2880.00),
                 ("Ergonomic Mesh Chair", "9403", 6, 6450.00, 38700.00),
                 ("Document Shredder, Cross-cut", "8472", 1, 8999.00, 8999.00))
    y = 612
    for i, r in enumerate(rows, 1):
        for (x, a, _), v in zip(cols, [str(i), r["description"], r["sku"], f"{r['quantity']}",
                                       f"{r['unit_price']:,.2f}", f"{r['amount']:,.2f}"]):
            text(c, x, y, v, 9, False, a)
        y -= 18
    c.line(40, y + 6, 555, y + 6)
    for k, v, b in [("Sub Total", "61,979.00", False), ("IGST @ 18%", "11,156.22", False),
                    ("Round Off", "-0.22", False), ("Grand Total (INR)", "73,135.00", True)]:
        y -= 14
        text(c, 460, y, k, 9, b, "r")
        text(c, 545, y, v, 9, b, "r")
    text(c, 50, 90, "Payment by NEFT within 30 days. This is a computer generated invoice.", 8)
    c.save()
    expect("01_gst_tax_invoice", document_type="invoice", document_number="SOS/25-26/0417",
           reference_number="MLL-PO-2291", issue_date="2025-11-18", due_date="2025-12-18",
           vendor={"name": "Sahyadri Office Supplies Pvt Ltd", "address": "14 Residency Road, Bengaluru 560025", "tax_id": seller},
           customer={"name": "Meridian Learning Labs", "address": "88 Senapati Bapat Marg, Pune 411016", "tax_id": buyer}, currency="INR",
           line_items=rows, subtotal=61979.0, tax=11156.22, rounding=-0.22, total=73135.0)


def studio_invoice(path, number, issued, due, total, tax=374.0):
    """Layout 2: airy US invoice, amount due on top, no rules, no item codes."""
    c = canvas.Canvas(str(path), pagesize=LETTER, invariant=1)
    c.setFillColor(colors.HexColor("#0f5e59"))
    c.rect(0, 742, 612, 50, stroke=0, fill=1)
    text(c, 50, 760, "Northlight Design Studio", 16, True, color=colors.white)
    text(c, 562, 762, "INVOICE", 12, True, "r", colors.white)
    text(c, 50, 720, "410 Alder Street, Portland, OR 97205", 9)
    grey = colors.HexColor("#6b7680")
    for x, k, v in [(50, "Invoice #", number), (190, "Date of issue", issued),
                    (330, "Payment due", due), (470, "Amount due", f"${total}")]:
        text(c, x, 685, k, 8, color=grey)
        text(c, x, 670, v, 11, True)
    text(c, 50, 635, "Billed to", 8, color=grey)
    text(c, 50, 620, "Harbor & Pine Coffee Co.", 10, True)
    text(c, 50, 607, "77 Wharf Lane, Seattle, WA 98101")
    for x, a, h in [(50, "l", "Item"), (390, "r", "Hours"), (475, "r", "Unit price"), (562, "r", "Amount")]:
        text(c, x, 570, h, 8, False, a, grey)
    rows = items(("Brand identity workshop", None, 6, 150.0, 900.0),
                 ("Packaging design, 3 variants", None, 24, 125.0, 3000.0),
                 ("Print-ready artwork export", None, 3.5, 100.0, 350.0))
    y = 548
    for r in rows:
        text(c, 50, y, r["description"], 10)
        text(c, 390, y, f"{r['quantity']:g}", 10, False, "r")
        text(c, 475, y, f"${r['unit_price']:,.2f}", 10, False, "r")
        text(c, 562, y, f"${r['amount']:,.2f}", 10, False, "r")
        y -= 22
    y -= 14
    for k, v, b in [("Subtotal", "$4,250.00", False), ("Discount", "-$250.00", False),
                    ("Sales tax (9.35%)", f"${tax:,.2f}", False), ("Shipping", "$18.00", False),
                    ("Total", f"${total}", True)]:
        text(c, 475, y, k, 10, b, "r")
        text(c, 562, y, v, 10, b, "r")
        y -= 17
    text(c, 50, 80, "Thank you for your business. Pay by bank transfer.", 9)
    c.save()
    return rows


def studio_expect(name, rows, **changes):
    expect(name, **(dict(
        document_type="invoice", document_number="NDS-1088", issue_date="2025-10-05", due_date="2025-11-04",
        vendor={"name": "Northlight Design Studio", "address": "410 Alder Street, Portland, OR 97205"},
        customer={"name": "Harbor & Pine Coffee Co.", "address": "77 Wharf Lane, Seattle, WA 98101"},
        currency="USD", line_items=rows, subtotal=4250.0, discount=250.0, tax=374.0,
        shipping=18.0, total=4392.0) | changes))


def euro_text():
    (OUT / "03_euro_invoice.txt").write_text("""\
Van der Berg Fietsen B.V.
Prinsengracht 210, 1016 HD Amsterdam
VAT ID: NL861234567B01

INVOICE

Invoice number: 2025-00731
Invoice date:   03.09.2025
Due date:       17.09.2025

Bill to:
Radwerk Koeln GmbH
Aachener Str. 51, 50674 Koeln

Description                      Qty     Unit price       Amount
----------------------------------------------------------------
City bike frame, 54 cm             5         389,00     1.945,00
Hydraulic brake set               10          74,50       745,00
LED front light                   20          18,95       379,00
----------------------------------------------------------------
Subtotal                                                3.069,00
VAT 21%                                                   644,49
Shipping                                                   95,00
Total EUR                                               3.808,49

Payment by SEPA transfer.
""", "utf-8")
    expect("03_euro_invoice", document_type="invoice", document_number="2025-00731",
           issue_date="2025-09-03", due_date="2025-09-17",
           vendor={"name": "Van der Berg Fietsen B.V.", "address": "Prinsengracht 210, 1016 HD Amsterdam", "tax_id": "NL861234567B01"},
           customer={"name": "Radwerk Koeln GmbH", "address": "Aachener Str. 51, 50674 Koeln"}, currency="EUR",
           line_items=items(("City bike frame, 54 cm", None, 5, 389.0, 1945.0),
                            ("Hydraulic brake set", None, 10, 74.5, 745.0),
                            ("LED front light", None, 20, 18.95, 379.0)),
           subtotal=3069.0, tax=644.49, shipping=95.0, total=3808.49)


def font(size, bold=False):
    names = ["consolab.ttf", "DejaVuSansMono-Bold.ttf"] if bold else ["consola.ttf", "DejaVuSansMono.ttf"]
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def receipt(path, lines, angle, noise, width=620):
    """Layouts 3 and 4: narrow till receipts, photographed slightly askew."""
    rng = random.Random(7)
    image = Image.new("RGB", (width, 60 + 34 * len(lines)), "#fbfaf6")
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):
        y = 30 + i * 34
        if isinstance(line, tuple):
            f = font(24, line[0].startswith("TOTAL"))
            draw.text((30, y), line[0], font=f, fill="#26262a")
            draw.text((width - 30, y), line[1], font=f, fill="#26262a", anchor="ra")
        elif line == "-":
            draw.line((30, y + 14, width - 30, y + 14), fill="#77777c", width=2)
        else:
            draw.text((width / 2, y), line, font=font(24, i == 0), fill="#26262a", anchor="ma")
    image = image.rotate(angle, expand=True, fillcolor="#5b6067", resample=Image.BICUBIC)
    pixels = image.load()
    for _ in range(noise):
        x, y = rng.randrange(image.width), rng.randrange(image.height)
        pixels[x, y] = tuple(max(0, v - 70) for v in pixels[x, y])
    image.filter(ImageFilter.GaussianBlur(0.5)).save(path, quality=88)


def receipts():
    receipt(OUT / "04_cafe_receipt.png", [
        "THE COPPER KETTLE", "12 Church Street, Bengaluru", "-",
        ("Receipt No: 88213", "14/12/2025"), "-",
        ("2 x Masala Chai @ 60.00", "120.00"), ("1 x Veg Club Sandwich @ 220.00", "220.00"),
        ("3 x Butter Cookie @ 35.00", "105.00"), "-",
        ("Subtotal", "445.00"), ("CGST 2.5%", "11.13"), ("SGST 2.5%", "11.13"),
        ("Round off", "-0.26"), ("TOTAL Rs.", "467.00"), "-", ("Paid by", "UPI"), "Thank you, visit again"],
        1.0, 2500)
    expect("04_cafe_receipt", document_type="receipt", document_number="88213", issue_date="2025-12-14",
           vendor={"name": "THE COPPER KETTLE", "address": "12 Church Street, Bengaluru"}, currency="INR",
           line_items=items(("Masala Chai", None, 2, 60.0, 120.0), ("Veg Club Sandwich", None, 1, 220.0, 220.0),
                            ("Butter Cookie", None, 3, 35.0, 105.0)),
           subtotal=445.0, tax=22.26, rounding=-0.26, total=467.0, payment_method="UPI")
    receipt(OUT / "05_grocery_receipt.jpg", [
        "GREENFIELD MARKET", "Unit 4, Mill Road, Cambridge", "-",
        ("Date: 07 Dec 2025", "Till 3"), "-",
        ("Wholemeal Bread", "1.85"), ("Free Range Eggs 12", "3.40"), ("Olive Oil 500ml", "7.25"),
        ("Cheddar 400g", "4.10"), "-", ("TOTAL GBP", "16.60"),
        ("VAT included", "0.00"), ("Card", "16.60"), "Prices include VAT"], -0.8, 1800, 560)
    expect("05_grocery_receipt", document_type="receipt", issue_date="2025-12-07",
           vendor={"name": "GREENFIELD MARKET", "address": "Unit 4, Mill Road, Cambridge"}, currency="GBP",
           line_items=items(("Wholemeal Bread", None, None, None, 1.85), ("Free Range Eggs 12", None, None, None, 3.4),
                            ("Olive Oil 500ml", None, None, None, 7.25), ("Cheddar 400g", None, None, None, 4.1)),
           total=16.6, payment_method="Card")


def purchase_order():
    """Layout 5: PO. The buyer is on the letterhead, the vendor is in a box."""
    c = canvas.Canvas(str(OUT / "06_purchase_order.pdf"), pagesize=A4, invariant=1)
    text(c, 50, 790, "Kaveri Robotics Ltd", 13, True)
    text(c, 50, 776, "Plot 9, SIPCOT Industrial Park, Chennai 602105")
    text(c, 545, 790, "PURCHASE ORDER", 15, True, "r")
    text(c, 545, 772, "PO Number: KR-PO-7750", 9, False, "r")
    text(c, 545, 759, "Order Date: 02 Dec 2025", 9, False, "r")
    text(c, 545, 746, "Delivery Date: 20 Dec 2025", 9, False, "r")
    c.setFillColor(colors.HexColor("#eef1f4"))
    c.rect(50, 665, 235, 60, stroke=0, fill=1)
    c.rect(310, 665, 235, 60, stroke=0, fill=1)
    for x, h, a, b in [(60, "Vendor:", "Trinetra Components LLP", "5 Peenya Phase II, Bengaluru 560058"),
                       (320, "Ship To:", "Kaveri Robotics Stores", "Gate 3, SIPCOT, Chennai 602105")]:
        text(c, x, 710, h, 8, True)
        text(c, x, 696, a, 10)
        text(c, x, 682, b, 8.5)
    cols = [(50, "l", "Item Code"), (130, "l", "Description"), (375, "r", "Qty"), (455, "r", "Unit Price"),
            (545, "r", "Total")]
    for x, a, h in cols:
        text(c, x, 635, h, 9, True, a)
    c.line(50, 628, 545, 628)
    rows = items(("NEMA 17 Stepper Motor", "TC-1701", 50, 845.0, 42250.0),
                 ("Limit Switch, Roller Lever", "TC-0338", 200, 38.5, 7700.0),
                 ("Aluminium Extrusion 20x20, 1 m", "TC-2020", 80, 312.0, 24960.0))
    y = 612
    for r in rows:
        for (x, a, _), v in zip(cols, [r["sku"], r["description"], str(r["quantity"]),
                                       f"{r['unit_price']:,.2f}", f"{r['amount']:,.2f}"]):
            text(c, x, y, v, 9, False, a)
        y -= 18
    c.line(50, y + 6, 545, y + 6)
    for k, v in [("Subtotal", "74,910.00"), ("GST 18%", "13,483.80"), ("Freight", "1,500.00"),
                 ("Order Total INR", "89,893.80")]:
        y -= 15
        text(c, 455, y, k, 9, k.startswith("Order"), "r")
        text(c, 545, y, v, 9, k.startswith("Order"), "r")
    c.save()
    expect("06_purchase_order", document_type="purchase_order", document_number="KR-PO-7750",
           issue_date="2025-12-02", due_date="2025-12-20", vendor={"name": "Trinetra Components LLP", "address": "5 Peenya Phase II, Bengaluru 560058"},
           customer={"name": "Kaveri Robotics Ltd", "address": "Plot 9, SIPCOT Industrial Park, Chennai 602105"}, currency="INR", line_items=rows, subtotal=74910.0,
           tax=13483.8, shipping=1500.0, total=89893.8)


def email_order():
    """Layout 6: no table at all. Rules cannot read this; a language model can."""
    (OUT / "07_email_order.txt").write_text("""\
Subject: Purchase order BT-5521 for next week

Hi Farida,

Please treat this as our purchase order, number BT-5521, dated 9 December 2025.
We'd like thirty of the walnut serving boards at $22 each, and a dozen linen
aprons at $18.50 apiece. That's $660 for the boards and $222 for the aprons.

With delivery at $40 we make it $922 all in. No tax, we're exempt.
We need everything by 16 December 2025.

Thanks,
Tom
Birch Table Restaurant Group
(ordering from Farida's Woodcraft)
""", "utf-8")
    expect("07_email_order", document_type="purchase_order", document_number="BT-5521",
           issue_date="2025-12-09", due_date="2025-12-16", vendor={"name": "Farida's Woodcraft"},
           customer={"name": "Birch Table Restaurant Group"}, currency="USD",
           line_items=items(("walnut serving boards", None, 30, 22.0, 660.0),
                            ("linen aprons", None, 12, 18.5, 222.0)), shipping=40.0, total=922.0)


def scanned():
    """Image-only PDF: the studio layout printed, scanned and re-saved."""
    import pypdfium2
    temp = OUT / "_temp.pdf"
    rows = studio_invoice(temp, "NDS-1091", "Nov 12, 2025", "Dec 12, 2025", "4,392.00")
    pdf = pypdfium2.PdfDocument(temp.read_bytes())
    page = pdf[0].render(scale=2).to_pil().convert("L")
    pdf.close()
    temp.unlink()
    page.rotate(0.4, fillcolor=235, resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(0.6)).save(
        OUT / "09_scanned_invoice.pdf", resolution=144, quality=80)
    studio_expect("09_scanned_invoice", rows, document_number="NDS-1091",
                  issue_date="2025-11-12", due_date="2025-12-12")


if __name__ == "__main__":
    (OUT / "expected").mkdir(parents=True, exist_ok=True)
    gst_invoice()
    r = studio_invoice(OUT / "02_studio_invoice.pdf", "NDS-1088", "Oct 5, 2025", "Nov 4, 2025", "4,392.00")
    studio_expect("02_studio_invoice", r)
    euro_text()
    receipts()
    purchase_order()
    email_order()
    # Deliberately wrong: the total is 90.00 too high and it is due before it was issued.
    r = studio_invoice(OUT / "08_bad_invoice.pdf", "NDS-1090", "Oct 20, 2025", "Sep 20, 2025", "4,482.00")
    studio_expect("08_bad_invoice", r, document_number="NDS-1090", issue_date="2025-10-20",
                  due_date="2025-09-20", total=4482.0)
    scanned()
    print(f"Samples written to {OUT}")
