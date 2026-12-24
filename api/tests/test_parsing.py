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
    assert "within 30 days of delivery if it is unused" in opened.text
    everything = " ".join(b.text + b.heading for b in p.blocks)
    assert "valid from" not in everything and "Page 2" not in everything


def test_tables_keep_their_column_names():
    pdf_table = next(b for b in demo_file("ember-2-manual.pdf").blocks
                     if b.heading == "Technical details")
    assert "Weight: 385 g with windshield" in pdf_table.text
    word_table = demo_file("shipping-faq.docx").blocks[0]
    assert "Standard. Price: £3.95, free over £50. Time: 3 to 5 working days" in word_table.text


def test_a_web_page_loses_its_menu_and_footer():
    p = demo_file("tent-care-guide.html")
    everything = " ".join(b.text for b in p.blocks)
    assert p.title == "Tent care guide" and "Basket" not in everything
    assert "Newsletter" not in everything and "washing machine" in everything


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
