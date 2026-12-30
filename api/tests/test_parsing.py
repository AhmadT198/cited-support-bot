import io
import os
import sys
import zipfile

import pytest
from docx import Document as Word
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from bot import demo, parsing
from bot.parsing import BadFile, read


def demo_file(name):
    return read((demo.FILES / name).read_bytes(), name)


def pdf(draw, **kw):
    out = io.BytesIO()
    c = Canvas(out, pagesize=A4, **kw)
    draw(c)
    c.save()
    return out.getvalue()


def test_a_pdf_keeps_its_title_sections_and_pages_and_loses_its_footer():
    p = demo_file("returns-policy-v3.pdf")
    opened = next(b for b in p.blocks if b.heading == "3. Opened items")
    assert (p.title, p.pages, opened.page) == ("Returns Policy", 3, 2)
    assert "within 30 days of delivery if it still works" in opened.text
    everything = " ".join(b.text + b.heading for b in p.blocks)
    assert "valid from" not in everything and "Page 2" not in everything


def test_tables_keep_their_column_names():
    pdf_table = next(b for b in demo_file("robot-vacuum-manual.pdf").blocks
                     if b.heading == "Technical details")
    assert "Weight: 3.2 kg with battery" in pdf_table.text
    word_table = demo_file("delivery-faq.docx").blocks[0]
    assert "Standard. Price: £3.95, free over £50. Time: 3 to 5 working days" in word_table.text


LEFT = """\
Read all warnings before you use the charger for the
first time. Keep the charger dry and out of the reach of
children. A wet charger can give you a shock. Do not use
it outdoors, and do not pull it out by the cable, because
the wires inside can break. Unplug it before you clean it
and use a dry cloth. Never use soap, alcohol or a damp
sponge on the contacts of the charger.""".splitlines()
RIGHT = """\
Charge the battery fully before you store the drill for a
long time. A battery that stays empty for months loses its
power for good. The light turns green when charging is
done, which takes about two hours. The battery may get
warm while it charges. That is normal and no reason to
stop. If it gets too hot to touch, unplug it, let it cool
down for an hour and then try again.""".splitlines()


def two_columns(c, bold=()):
    c.setFont("Helvetica-Bold", 16)
    c.drawString(60, 780, "Charging and storing your new cordless drill at home")
    for x, lines, down in ((60, LEFT, 0), (320, RIGHT, 5)):  # their lines are not level
        for i, text in enumerate(lines):
            c.setFont("Helvetica-Bold" if text in bold else "Helvetica", 8)
            c.drawString(x, 740 - down - 10 * i, text)


def test_two_columns_are_read_one_after_the_other():
    text = " ".join(b.text for b in read(pdf(two_columns), "x.pdf").blocks)
    assert text == " ".join(LEFT + RIGHT)


def test_bold_lines_inside_a_paragraph_are_no_headings():
    p = read(pdf(lambda c: two_columns(c, bold=LEFT[1:3])), "x.pdf")
    assert {b.heading for b in p.blocks} == {""}
    assert " ".join(LEFT) in p.blocks[0].text


def test_a_frame_that_is_no_table_loses_no_words():
    def boxes(c):  # two boxes that touch at one corner, with text beside each of them
        c.setFont("Helvetica", 9)
        c.rect(60, 700, 200, 40)
        c.rect(260, 660, 200, 40)
        c.drawString(70, 716, "Never charge a wet battery.")
        c.drawString(270, 716, "Dry it for a day first.")
        c.drawString(70, 676, "Keep it out of the sun.")
        c.drawString(270, 676, "Heat shortens its life.")
    text = " ".join(b.text for b in read(pdf(boxes), "x.pdf").blocks)
    for part in ("Never charge a wet battery.", "Dry it for a day first.",
                 "Keep it out of the sun.", "Heat shortens its life."):
        assert part in text


def test_a_pdf_with_nothing_but_a_table_is_read():
    def prices(c):
        c.setFont("Helvetica", 9)
        for y, row in ((716, ("Part", "Price")), (696, ("Water filter", "12 pounds"))):
            c.drawString(70, y, row[0])
            c.drawString(200, y, row[1])
        c.grid([60, 190, 300], [690, 710, 730])
    p = read(pdf(prices), "prices.pdf")
    assert [b.text for b in p.blocks] == ["Part: Price\nWater filter: 12 pounds"]


def test_names_stay_with_their_values_in_a_list_without_lines():
    rows = [(f"Part number {i} of the machine", f"{i} pieces in the box") for i in range(10, 30)]

    def draw(c):
        for i, (name, value) in enumerate(rows):
            c.setFont("Helvetica", 9)
            c.drawString(60, 780 - 14 * i, name)
            c.drawString(320 if i % 2 else 330, 780 - 14 * i, value.split()[0])
    text = " ".join(b.text for b in read(pdf(draw), "x.pdf").blocks)
    assert "Part number 12 of the machine 12" in text


def test_a_word_split_at_the_end_of_a_line_is_put_together():
    def draw(c):
        for i, t in enumerate(["The battery needs a dry place with a constant tempera-",
                               "ture. Use the self-cleaning mode of the brand-new Anglo-",
                               "Swiss model, and wait."]):
            c.drawString(60, 700 - 13 * i, t)
    text = read(pdf(draw), "x.pdf").blocks[0].text
    assert "constant temperature. Use the self-cleaning mode" in text and "Anglo- Swiss" in text


def test_a_web_page_loses_its_menu_and_footer():
    p = demo_file("coffee-machine-care.html")
    everything = " ".join(b.text for b in p.blocks)
    assert p.title == "Coffee machine care" and "Basket" not in everything
    assert "Newsletter" not in everything and "descaling liquid" in everything


def test_bold_lines_the_same_size_as_the_text_are_headings():
    def draw(c):
        for y, font, text in ((700, "Helvetica-Bold", "Opening hours"),
                              (680, "Helvetica", "We open at nine and close at five every day."),
                              (640, "Helvetica-Bold", "Parking"),
                              (620, "Helvetica", "There are four free spaces behind the shop.")):
            c.setFont(font, 11)
            c.drawString(72, y, text)
    p = read(pdf(draw), "shop_info.pdf")
    assert [(b.heading, b.text[:7]) for b in p.blocks] == [
        ("Opening hours", "We open"), ("Parking", "There a")]
    assert p.title == "shop info"  # no big title, so the file name


@pytest.mark.parametrize(("name", "data", "message"), [
    ("x.exe", b"MZ", "Please use a PDF"),
    ("x.pdf", b"not a pdf", "can't be opened as a PDF"),
    ("x.docx", b"not a zip", "can't be opened as a Word"),
    ("x.pdf", b"", "can't be opened"),
    ("x.html", b"<html><body><nav>Menu</nav></body></html>", "No text"),
    ("x.html", b"a" * (parsing.MAX_BYTES + 1), "larger than 4 MB")])
def test_a_bad_file_gets_a_clear_message(name, data, message):
    with pytest.raises(BadFile, match=message):
        read(data, name)


def test_a_scan_and_a_locked_pdf_say_what_to_do():
    with pytest.raises(BadFile, match="text recognition"):
        read(pdf(lambda c: c.rect(100, 100, 50, 50)), "scan.pdf")
    with pytest.raises(BadFile, match="password"):
        read(pdf(lambda c: c.drawString(72, 700, "secret"), encrypt="pw"), "locked.pdf")


def test_a_word_file_that_unpacks_to_a_huge_size_is_refused():
    out = io.BytesIO()
    Word().save(out)
    with zipfile.ZipFile(out, "a", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/media/x.bin", b"0" * 60_000_000)
    assert len(out.getvalue()) < 200_000
    with pytest.raises(BadFile, match="too large once unpacked"):
        read(out.getvalue(), "bomb.docx")


def test_a_file_that_never_finishes_is_stopped(monkeypatch):
    monkeypatch.setattr(parsing, "SECONDS", -4)  # leaves one second in total
    monkeypatch.setattr(parsing.sys, "executable", "/usr/bin/yes")
    with pytest.raises(BadFile, match="too complex"):
        read(b"x", "slow.html")


def test_the_reader_process_gets_no_secrets(monkeypatch):
    seen = {}
    real = parsing.subprocess.run

    def spy(*a, **kw):
        seen.update(kw["env"])
        return real(*a, **kw)
    monkeypatch.setenv("GOOGLE_API_KEY", "fake")
    monkeypatch.setattr(parsing.subprocess, "run", spy)
    read(b"<p>Hello there</p>", "a.html")
    assert "GOOGLE_API_KEY" not in seen


def test_the_reader_process_finds_its_packages_where_this_one_does(monkeypatch):
    """As on Vercel, where a plain Python doesn't know the installed packages."""
    monkeypatch.setattr(parsing.sys, "executable", os.path.realpath(sys.executable))
    assert read(b"<p>Hello there</p>", "a.html").blocks[0].text == "Hello there"


def test_a_broken_reader_process_is_logged(monkeypatch, caplog):
    monkeypatch.setattr(parsing.sys, "path", [])
    monkeypatch.setattr(parsing.sys, "executable", os.path.realpath(sys.executable))
    with pytest.raises(BadFile, match="too complex"):
        read(b"<p>Hello there</p>", "a.html")
    assert "No module named" in caplog.text
