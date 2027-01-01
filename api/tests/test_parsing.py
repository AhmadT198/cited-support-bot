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


def test_lines_that_cut_through_words_make_no_table():
    def draw(c):
        c.setFont("Helvetica", 9)
        for i, t in enumerate(["Specifications of the unit", "Consumption at full power",
                               "Temperature while it works"]):
            c.drawString(70, 716 - 20 * i, t)
        c.grid([60, 95, 140, 300], [670, 690, 710, 730])
    text = words_of(read(pdf(draw), "x.pdf"))
    for t in ("Specifications of the unit", "Consumption at full power", "Temperature while it"):
        assert t in text


def test_a_table_crossed_by_a_decoration_keeps_its_columns():
    rows = [("Problem", "What to do"), ("There is no power", "Plug the cable in firmly"),
            ("The picture is poor", "Clean the disc with a cloth"),
            ("There is a loud hum", "Move the speakers further apart")]

    def draw(c):
        c.setFont("Helvetica", 9)
        for i, (x, y) in enumerate(rows):
            c.drawString(70, 716 - 20 * i, x)
            c.drawString(210, 716 - 20 * i, y)
        c.grid([60, 90, 110, 200, 360], [650, 670, 690, 710, 730])  # 90 and 110 are decoration
    text = words_of(read(pdf(draw), "x.pdf"))
    assert "The picture is poor: Clean the disc with a cloth" in text


def test_a_sentence_across_a_table_stays_whole():
    def draw(c):
        c.setFont("Helvetica", 9)
        c.drawString(70, 736, "Read this list before you call the customer service of the shop.")
        for i in range(9):
            c.drawString(70, 716 - 20 * i, f"Problem number {i}")
            c.drawString(210, 716 - 20 * i, f"Answer number {i}")
        c.grid([60, 90, 110, 200, 360], [550 + 20 * i for i in range(11)])
    text = words_of(read(pdf(draw), "x.pdf"))
    assert "you call the customer service of the shop." in text
    assert "Problem number 4: Answer number 4" in text or "Problem number 4. " in text


def test_a_line_between_two_words_of_a_sentence_is_no_column_either():
    def draw(c):
        c.setFont("Courier", 10)  # every letter is 6 points wide
        for i, t in enumerate(["Place the unit so that it is level.",
                               "Leave the back so that air gets in",
                               "Close the door so that it clicks."]):
            c.drawString(70, 716 - 20 * i, t)
        c.grid([60, 157, 172, 300], [670, 690, 710, 730])  # both stand between two words
    text = words_of(read(pdf(draw), "x.pdf"))
    assert "Place the unit so that it is level." in text and "Leave the back so that air" in text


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


def words_of(p):
    return " ".join(f"{b.heading} {b.text}" for b in p.blocks)


def test_a_page_in_larger_type_is_text_and_not_a_pile_of_headings():
    def draw(c):
        for size, lines in ((8, LEFT * 6), (10, RIGHT)):  # most of the manual, then the warnings
            c.setFont("Helvetica", size)
            for i, t in enumerate(lines):
                c.drawString(60, 760 - 12 * i, t)
            c.showPage()
    p = read(pdf(draw), "x.pdf")
    assert " ".join(RIGHT) in " ".join(b.text for b in p.blocks if b.page == 2)


def test_steps_set_as_headings_are_all_kept():
    steps = ["3. Using the unit", "1. Press the START button.", "2. Remove the arm cuff.",
             "3. Press the button again to turn it off."]

    def draw(c):
        c.setFont("Helvetica-Bold", 24)
        c.drawString(60, 800, "Manual")
        for i, t in enumerate(steps):
            c.setFont("Helvetica-Bold", 16)
            c.drawString(60, 760 - 40 * i, t)
        c.setFont("Helvetica", 9)
        for i, t in enumerate(LEFT):
            c.drawString(60, 600 - 12 * i, t)
        c.setFont("Helvetica-Bold", 16)
        c.drawString(60, 400, "The very last line")  # nothing comes after it
    text = words_of(read(pdf(draw), "x.pdf"))
    for t in [*steps, "The very last line"]:
        assert t in text


def test_a_chapter_and_its_first_section_both_stay_in_the_heading():
    def draw(c):
        c.setFont("Helvetica-Bold", 20)
        c.drawString(60, 780, "Manual")
        c.setFont("Helvetica-Bold", 14)
        c.drawString(60, 740, "Cleaning")
        c.drawString(60, 700, "The water tank")
        c.setFont("Helvetica", 9)
        c.drawString(60, 680, "Rinse it once a week with cold water.")
        c.drawString(60, 668, "Let it dry before you put it back.")
    assert read(pdf(draw), "x.pdf").blocks[0].heading == "Cleaning: The water tank"


def test_sideways_and_hidden_letters_stay_out_of_the_sentences():
    def draw(c):
        c.setFont("Helvetica", 9)
        for i, t in enumerate(LEFT):
            c.drawString(60, 700 - 12 * i, t)
        c.setFont("Helvetica", 2)
        c.drawString(40, 700, "neddih")
        c.setFont("Helvetica", 9)
        c.rotate(90)
        c.drawString(640, -45, "Turn off first")
    p = read(pdf(draw), "x.pdf")
    assert " ".join(LEFT) in p.blocks[0].text
    assert "neddih" not in words_of(p) and "Turn off first" in words_of(p)


def test_margins_follow_the_size_of_each_page():
    def draw(c):  # a wide sheet after a tall page: its middle is in the tall page's margin
        c.setFont("Helvetica", 9)
        c.drawString(60, 400, "Keep this manual.")
        for _ in range(2):
            c.showPage()
            c.setPageSize((800, 300))
            c.setFont("Helvetica", 9)
            c.drawString(60, 230, "Unplug the unit first.")
            c.drawString(60, 150, "Then open the lid.")
    assert words_of(read(pdf(draw), "x.pdf")).count("Unplug the unit first.") == 2


def test_a_whole_column_in_the_first_row_is_no_column_name():
    codes = " ".join(f"{i}" for i in range(8300, 8330))
    assert parsing.table_text([["Country", codes], ["Austria", "6584"], ["Spain", "6983"]]) \
        == f"Country: {codes}\nAustria: 6584\nSpain: 6983"
    text = parsing.table_text([["Land", codes, "Price"], ["Austria", "6584", "3"]])
    assert codes in text and f"{codes}: 6584" not in text and "Price: 3" in text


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


PARTS = ["Trigger switch", "Main handle", "Blade lock", "End cap", "Side handle"]


def parts_beside_a_warning(c):
    c.setFont("Helvetica", 8)
    c.drawString(60, 800, "Fig. A")
    for i, (x, y) in enumerate([(90, 760), (200, 760), (240, 740), (70, 700), (300, 690)], 1):
        c.drawString(x, y, str(i))  # the numbers in the drawing itself
    for i, name in enumerate(PARTS, 1):
        c.drawString(64, 600 - 11 * i, str(i))
        c.drawString(72, 600 - 11 * i, name)
    for i, text in enumerate(LEFT[:5]):
        c.drawString(300, 592 - 9.5 * i, text)


def test_a_list_of_parts_is_kept_apart_from_the_text_beside_it():
    blocks = read(pdf(parts_beside_a_warning), "x.pdf").blocks
    parts = next(b for b in blocks if "Trigger" in b.text)
    assert parts.text == "\n".join(f"{i} {n}" for i, n in enumerate(PARTS, 1))
    assert parts.heading == "Fig. A"
    assert any(" ".join(LEFT[:5]) in b.text for b in blocks)


def test_a_part_with_a_long_name_keeps_all_of_it():
    def draw(c):
        c.setFont("Helvetica", 8)
        y = 600
        for i, name in enumerate(PARTS, 1):
            c.drawString(64, y, str(i))
            c.drawString(72, y, name)
            if i == 2:
                y -= 9
                c.drawString(72, y, "with rubber grip")
            y -= 11
    text = read(pdf(draw), "x.pdf").blocks[0].text
    assert "2 Main handle with rubber grip\n3 Blade lock" in text


def test_numbers_that_do_not_count_up_are_no_list_of_parts():
    def draw(c):
        c.setFont("Helvetica", 8)
        for i, (n, name) in enumerate([(2, "days"), (5, "hours"), (6, "weeks"), (9, "months")]):
            c.drawString(64, 600 - 11 * i, str(n))
            c.drawString(72, 600 - 11 * i, name)
    assert read(pdf(draw), "x.pdf").blocks[0].text == "2 days 5 hours 6 weeks 9 months"


def test_a_sign_without_a_letter_is_left_out():
    assert parsing.clean("Warning(cid:31)Hot (cid:3)") == "Warning Hot"


def test_words_stay_apart_in_a_file_without_spaces():
    def draw(c):
        c.setFont("Helvetica", 8)
        for i, text in enumerate(LEFT):
            x = 60
            for word in text.split():
                c.drawString(x, 700 - 10 * i, word)
                x += c.stringWidth(word) + 2  # closer than the usual 3 points
    assert " ".join(b.text for b in read(pdf(draw), "x.pdf").blocks) == " ".join(LEFT)
