"""Write the invented shop's documents. Everything here is made up.

    cd api && uv run python ../demo/make_files.py
"""

from pathlib import Path

from docx import Document
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUT = Path(__file__).parent / "files"
SHOP = "Demo Shop"
css = getSampleStyleSheet()
BODY = ParagraphStyle("b", parent=css["BodyText"], fontSize=11, leading=15.5, spaceAfter=8)
HEAD = ParagraphStyle("h", parent=css["Heading2"], fontSize=14, spaceBefore=12, spaceAfter=5)
TITLE = ParagraphStyle("t", parent=css["Title"], fontSize=23, alignment=0, spaceAfter=14)


def pdf(name: str, title: str, footer: str, parts: list) -> None:
    def frame(canvas, doc):  # a running header and footer, as real files have
        canvas.setFont("Helvetica", 8)
        canvas.drawString(72, A4[1] - 36, f"{SHOP} | {title}")
        canvas.drawString(72, 36, footer)
        canvas.drawRightString(A4[0] - 72, 36, f"Page {doc.page}")

    flow = [Paragraph(title, TITLE)]
    for p in parts:
        if p == "PAGE":
            flow.append(PageBreak())
        elif isinstance(p, list):
            t = Table(p, hAlign="LEFT")
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                                   ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                                   ("FONTSIZE", (0, 0), (-1, -1), 10)]))
            flow += [t, Spacer(1, 10)]
        elif p.startswith("# "):
            flow.append(Paragraph(p[2:], HEAD))
        else:
            flow.append(Paragraph(p, BODY))
    SimpleDocTemplate(str(OUT / name), pagesize=A4, title=title, author=SHOP,
                      invariant=1).build(flow, onFirstPage=frame, onLaterPages=frame)


def word(name: str, title: str, parts: list[tuple[str, str | list]]) -> None:
    d = Document()
    d.core_properties.title = title
    d.add_heading(title, 0)
    for heading, body in parts:
        d.add_heading(heading, 1)
        if isinstance(body, str):
            d.add_paragraph(body)
            continue
        t = d.add_table(0, len(body[0]))
        for r in body:
            for cell, text in zip(t.add_row().cells, r, strict=True):
                cell.text = text
    d.save(OUT / name)


def returns(version: int, days: int) -> list:
    return [
        "# 1. About this policy",
        f"This is version {version} of our returns policy. It covers everything bought from "
        f"{SHOP}, online or in our shop in Bristol. It does not affect your legal rights.",
        "# 2. Unopened items",
        "You may return an unopened item within 60 days of delivery for a full refund. The "
        "packaging must be sealed and undamaged.",
        "PAGE",
        "# 3. Opened items",
        f"You may return an opened item within {days} days of delivery if it still works and "
        "everything from the box is included. This includes headphones. In-ear earbuds cannot be "
        "returned once their hygiene seal is broken.",
        "# 4. Return postage",
        "The customer pays for return postage. If an item arrives damaged or we sent the wrong "
        "one, we email a prepaid label within one working day.",
        "# 5. How to send something back",
        "Email returns@demoshop.example with your order number and the reason. We reply with a "
        "return code. Write the code on the outside of the parcel, not on the product box. Remove "
        "your accounts and personal data from the device first.",
        "PAGE",
        "# 6. Refunds",
        "Refunds go back to the original payment method within 5 working days of the item "
        "reaching our warehouse. We refund the item price. Express delivery fees are not "
        "refunded.",
        "# 7. Exchanges",
        "We do not swap items directly. To change a colour or model, return the item and place a "
        "new order.",
        "# 8. Sale items and gift cards",
        "Sale items can be returned like any other item. Gift cards cannot be returned or "
        "exchanged for cash.",
    ]


VACUUM = [
    "# Before first use",
    "Charge the robot vacuum for 4 hours before its first run. Pick up cables, socks and small "
    "toys from the floor. Use it indoors only, and never on wet floors.",
    "# What is in the box",
    "One robot vacuum, one charging dock, one side brush, one spare filter, one cleaning tool. "
    "Batteries are built in.",
    "# Technical details",
    [["Detail", "Value"], ["Height", "9.5 cm"], ["Weight", "3.2 kg with battery"],
     ["Running time", "up to 110 minutes per charge"], ["Dust box", "0.4 litres"],
     ["Highest step it can climb", "2 cm"], ["Wi-Fi", "2.4 GHz only"]],
    "PAGE",
    "# Setting up the dock",
    "Put the dock against a wall, on a hard floor. Leave 50 cm free on both sides and 1 metre in "
    "front. Keep it out of direct sunlight, which can confuse the sensors.",
    "# Connecting to Wi-Fi",
    "Hold the Home button for 5 seconds until the light blinks blue, then follow the steps in the "
    "app. The robot vacuum works with 2.4 GHz networks and not with 5 GHz ones.",
    "# What the lights mean",
    "Solid white means ready. Slow orange means the battery is low. A blinking red light means "
    "the main brush is stuck. A solid red light means the dust box is missing or full.",
    "PAGE",
    "# If the red light blinks",
    "Switch the robot vacuum off and turn it over. Lift out the main brush and remove any hair or "
    "threads from both ends. Click the brush back in and switch the robot vacuum on.",
    "# Cleaning and filters",
    "Empty the dust box after every run. Tap the filter clean once a week and replace it every 3 "
    "months. Do not wash the filter: water damages it. The dust box can be rinsed with cold water.",
    "# Battery and storage",
    "The battery loses capacity over time, which is normal. If you do not use the robot vacuum "
    "for more than 30 days, charge it fully, switch it off and store it in a dry place.",
]

DELIVERY = [
    ("How much does delivery cost?", [
        ("Service", "Price", "Time"), ("Standard", "£3.95, free over £50", "3 to 5 working days"),
        ("Express", "£8.95", "next working day"), ("Collect in Bristol", "free",
                                                   "ready in 2 hours")]),
    ("When will my order leave the warehouse?",
     "Orders placed before 2 pm on a working day leave the same day. Later orders leave on "
     "the next working day. We do not send parcels on Sundays or UK bank holidays."),
    ("Do you deliver outside the UK?",
     "Yes, to Ireland, France, Germany and the Netherlands. Delivery takes 5 to 8 working "
     "days and costs £14.95. You may have to pay import tax, which we cannot estimate."),
    ("Can you send spare batteries?",
     "Only to addresses in mainland Britain, and only by standard delivery. Loose lithium "
     "batteries cannot travel by air, so we do not send them to Northern Ireland, to islands or "
     "abroad."),
    ("Can I change the delivery address?",
     "Yes, until the parcel leaves the warehouse. Reply to your confirmation email with the "
     "new address. After that we cannot redirect it."),
    ("What if nobody is home?",
     "The courier tries twice, then leaves the parcel at a pick-up point for 7 days. After 7 "
     "days it comes back to us and we refund the item price, not the delivery."),
    ("My parcel is late or lost",
     "Wait 3 working days after the expected date, then contact us. We ask the courier to "
     "search. If it is not found within 5 working days, we send a replacement or a refund."),
]

# This one is the document that lives in Google Drive. The copy here is for running without Google.
WARRANTY = [
    ("How long is the warranty?", [
        ("Product", "Warranty"), ("Robot vacuums", "2 years"), ("Coffee machines", "2 years"),
        ("Headphones and earbuds", "1 year"), ("Built-in batteries", "6 months")]),
    ("What the warranty covers",
     "The warranty covers faults in materials and workmanship from the day of delivery. It does "
     "not cover drops, water damage, limescale, or repairs by anyone else."),
    ("How to report a fault",
     "Email repairs@demoshop.example with your order number, a short description and a photo or "
     "video of the fault. We answer within 2 working days."),
    ("Repair, replacement or refund",
     "We repair the item first. If we cannot repair it within 14 days, we replace it. If we have "
     "no replacement, we refund the item price."),
    ("Repairs after the warranty",
     "We still repair robot vacuums and coffee machines after the warranty has ended. Checking "
     "the machine costs £25. We send you a price before we repair anything."),
]

COFFEE = f"""<!doctype html><html lang="en"><head><title>Coffee machine care | {SHOP}</title></head>
<body>
<nav><a href="/">Home</a> <a href="/coffee">Coffee machines</a> <a href="/basket">Basket (0)</a></nav>
<main><h1>Coffee machine care</h1>
<h2>Before your first coffee</h2><p>Rinse the water tank, fill it with cold water and run two full
cycles without coffee. This removes dust from the factory.</p>
<h2>Cleaning every day</h2><p>Empty the drip tray and the grounds box. Wipe the milk nozzle with a
damp cloth straight after use. Don't put the water tank or the drip tray in a dishwasher: the heat
bends them.</p>
<h2>Descaling</h2><p>Descale the machine every 2 months, or when the orange light stays on. Use
descaling liquid made for coffee machines. Don't use vinegar: it damages the seals. Descaling takes
about 25 minutes. Afterwards, run two full tanks of clean water through the machine.</p>
<h2>Water under the machine</h2><p>First check that the drip tray isn't full and that the water tank
is pushed in all the way. If the machine still leaks, unplug it and contact us.</p>
<h2>Weak or cold coffee</h2><p>Use a finer grind and fill the basket to the line. Warm the cup with
hot water first. If the coffee stays cold, descale the machine.</p>
<h2>Which coffee to use</h2><p>Use whole beans or ground coffee. Don't use beans coated with sugar or
caramel: they block the grinder.</p></main>
<footer>© {SHOP}. Newsletter: 10% off your first order.</footer></body></html>"""

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    pdf("returns-policy-v2.pdf", "Returns Policy", "Version 2, valid from 1 March 2026",
        returns(2, 14))
    pdf("returns-policy-v3.pdf", "Returns Policy", "Version 3, valid from 1 December 2026",
        returns(3, 30))
    pdf("robot-vacuum-manual.pdf", "Robot Vacuum Manual", "Robot vacuum manual, 2026 edition",
        VACUUM)
    word("delivery-faq.docx", "Delivery FAQ", DELIVERY)
    word("warranty-and-repairs.docx", "Warranty and Repairs", WARRANTY)
    (OUT / "coffee-machine-care.html").write_text(COFFEE, encoding="utf-8")
    print(*sorted(p.name for p in OUT.iterdir()), sep="\n")
