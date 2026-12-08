from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from PIL import Image, ImageDraw, ImageFont
import docx
import os, pathlib; A = str(pathlib.Path(__file__).parent / "assets") + "/"; os.makedirs(A, exist_ok=True)
# 3-page PDF: invoice, letter, form
c = canvas.Canvas(A + "mixed.pdf", pagesize=A4)
pages = [
 ["INVOICE #INV-2026-0042", "Date: 2026-12-01", "Bill to: Ravi Kumar, Bengaluru", "Item: Cloud GPU hours x 120 @ Rs 85 = Rs 10,200", "GST 18%: Rs 1,836", "Total: Rs 12,036"],
 ["Dear Ms. Sharma,", "We are pleased to offer you the role of Data Engineer at Acme Labs.", "Your start date is 15 January 2027 and annual CTC is Rs 24,00,000.", "Regards, HR Team"],
 ["KYC FORM", "Name: Priya Nair", "PAN: ABCDE1234F", "Address: 12 MG Road, Kochi, Kerala 682016", "Phone: +91 98765 43210"],
]
for lines in pages:
    y = 780
    for i, ln in enumerate(lines):
        c.setFont("Helvetica-Bold" if i == 0 else "Helvetica", 16 if i == 0 else 12)
        c.drawString(60, y, ln); y -= 28
    c.showPage()
c.save()
# PNG of invoice text
img = Image.new("RGB", (900, 400), "white"); d = ImageDraw.Draw(img)
try: f = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 26)
except Exception: f = ImageFont.load_default()
for i, ln in enumerate(pages[0]): d.text((30, 30 + i*55), ln, fill="black", font=f)
img.save(A + "invoice.png")
# DOCX for document translation
doc = docx.Document(); doc.add_heading("Product Update", 1)
doc.add_paragraph("Our new speech model supports 22 Indian languages and runs twice as fast.")
doc.add_paragraph("Customers can start using it today from the dashboard.")
doc.save(A + "update.docx")
print("ok")
