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
SHOP = "Pinefold Camping"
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
        f"You may return an opened item within {days} days of delivery if it is unused. Stoves "
        "and burners that have been lit cannot be returned, for safety reasons. Sleeping bags "
        "must still have their hygiene seal.",
        "# 4. Return postage",
        "The customer pays for return postage. If an item arrives damaged or we sent the wrong "
        "one, we email a prepaid label within one working day.",
        "# 5. How to send something back",
        "Email returns@pinefold.example with your order number and the reason. We reply with a "
        "return code. Write the code on the outside of the parcel, not on the product box.",
        "PAGE",
        "# 6. Refunds",
        "Refunds go back to the original payment method within 5 working days of the item "
        "reaching our warehouse. We refund the item price. Express delivery fees are not "
        "refunded.",
        "# 7. Exchanges",
        "We do not swap items directly. To change a size or colour, return the item and place a "
        "new order.",
        "# 8. Sale items and gift cards",
        "Sale items can be returned like any other item. Gift cards cannot be returned or "
        "exchanged for cash.",
    ]


STOVE = [
    "# Before first use",
    "Read this manual before you light the Ember 2 stove. Use the stove outdoors only. Never use "
    "it inside a tent, a van or a closed porch: it produces carbon monoxide, which can kill.",
    "# What is in the box",
    "One Ember 2 burner, one folding pot support, one windshield, one carry bag. Gas is not "
    "included.",
    "# Technical details",
    [["Detail", "Value"], ["Weight", "385 g with windshield"], ["Power", "2.9 kW"],
     ["Boils 1 litre", "about 3 min 40 s in still air"], ["Largest pot", "22 cm wide, 3 litres"],
     ["Gas", "EN 417 threaded canisters, butane-propane mix"]],
    "PAGE",
    "# Connecting the gas",
    "Close the valve by turning it clockwise. Screw the canister on by hand, upright, until it is "
    "snug. Do not use tools. Brush soapy water over the joint: bubbles mean a leak. If you see "
    "bubbles, unscrew the canister outdoors and do not use the stove.",
    "# Lighting the stove",
    "Open the valve a quarter turn and press the igniter button. If it does not light within 5 "
    "seconds, close the valve and wait one minute before you try again.",
    "# If the igniter does not spark",
    "Dry the electrode with a cloth and check that its tip is 4 mm from the burner. The igniter "
    "can fail above 3,000 metres. A long match or a lighter works at any height.",
    "PAGE",
    "# Cleaning and storage",
    "Let the stove cool for 15 minutes. Wipe the burner with a damp cloth. Do not put any part in "
    "a dishwasher. Remove the canister before you store or transport the stove.",
    "# A weak or yellow flame",
    "A yellow flame usually means a blocked jet. Clean the jet with the pin in the carry bag. In "
    "the cold, a weak flame is normal: warm the canister in your hands or inside your jacket, "
    "never over a flame.",
    "# Warranty",
    "The Ember 2 has a 3-year warranty against faults in materials and workmanship. It does not "
    "cover damage from dropping, from the wrong gas or from repairs by anyone else.",
]


def shipping() -> None:
    d = Document()
    d.core_properties.title = "Shipping FAQ"
    d.add_heading("Shipping FAQ", 0)
    for q, a in [
        ("How much does delivery cost?", None),
        ("When will my order leave the warehouse?",
         "Orders placed before 2 pm on a working day leave the same day. Later orders leave on "
         "the next working day. We do not send parcels on Sundays or UK bank holidays."),
        ("Do you deliver outside the UK?",
         "Yes, to Ireland, France, Germany and the Netherlands. Delivery takes 5 to 8 working "
         "days and costs £14.95. You may have to pay import tax, which we cannot estimate."),
        ("Can you send gas canisters?",
         "Only to addresses in mainland Britain, and only by standard delivery. Gas cannot travel "
         "by air, so we do not send it to Northern Ireland, to islands or abroad."),
        ("Can I change the delivery address?",
         "Yes, until the parcel leaves the warehouse. Reply to your confirmation email with the "
         "new address. After that we cannot redirect it."),
        ("What if nobody is home?",
         "The courier tries twice, then leaves the parcel at a pick-up point for 7 days. After 7 "
         "days it comes back to us and we refund the item price, not the delivery."),
        ("My parcel is late or lost",
         "Wait 3 working days after the expected date, then contact us. We ask the courier to "
         "search. If it is not found within 5 working days, we send a replacement or a refund."),
    ]:
        d.add_heading(q, 1)
        if a:
            d.add_paragraph(a)
            continue
        rows = [("Service", "Price", "Time"), ("Standard", "£3.95, free over £50",
                "3 to 5 working days"), ("Express", "£8.95", "next working day"),
                ("Collect in Bristol", "free", "ready in 2 hours")]
        t = d.add_table(0, 3)
        for r in rows:
            for cell, text in zip(t.add_row().cells, r, strict=True):
                cell.text = text
    d.save(OUT / "shipping-faq.docx")


TENT = f"""<!doctype html><html lang="en"><head><title>Tent care guide | {SHOP}</title></head><body>
<nav><a href="/">Home</a> <a href="/tents">Tents</a> <a href="/basket">Basket (0)</a></nav>
<main><h1>Tent care guide</h1>
<h2>Before your first trip</h2><p>Pitch the tent once at home. Check that every pole and peg is
there. Our tents come with seams already taped, so you don't need to seal them.</p>
<h2>Drying your tent</h2><p>Never store a tent wet. Mould can start within 24 hours. If you have to
pack it wet, hang it up at home until both layers are completely dry.</p>
<h2>Washing</h2><p>Use cold water, a sponge and a soap made for tents. Don't use a washing machine,
a dryer or normal detergent: they strip the waterproof coating.</p>
<h2>When water stops beading</h2><p>Reproof the outer tent about once a year, or when water soaks in
instead of forming drops. Spray it on a clean, damp tent and let it dry for 24 hours.</p>
<h2>Repairing a small tear</h2><p>Clean the fabric, then stick a repair patch on both sides. Round
the corners of the patch so they don't lift. Leave it for 12 hours before you roll the tent up.</p>
<h2>Tent warranty</h2><p>Pinefold tents have a 2-year warranty. Damage from storms, sunlight or
storing the tent wet is not covered.</p></main>
<footer>© {SHOP}. Newsletter: 10% off your first order.</footer></body></html>"""

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    pdf("returns-policy-v2.pdf", "Returns Policy", "Version 2, valid from 1 March 2026",
        returns(2, 14))
    pdf("returns-policy-v3.pdf", "Returns Policy", "Version 3, valid from 1 December 2026",
        returns(3, 30))
    pdf("ember-2-manual.pdf", "Ember 2 Stove Manual", "Ember 2 manual, 2026 edition", STOVE)
    shipping()
    (OUT / "tent-care-guide.html").write_text(TENT, encoding="utf-8")
    print(*sorted(p.name for p in OUT.iterdir()), sep="\n")
