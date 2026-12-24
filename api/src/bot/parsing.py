"""Files in, blocks of text out, each with its heading and page.

    read(data, "policy.pdf")   ->  Parsed(title, pages, blocks)

A file comes from a stranger, so it is read in a separate process with limits on time and
memory. If a file breaks the reader, only that process ends.
"""

import io
import json
import logging
import os
import re
import resource
import subprocess
import sys
import zipfile
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import PurePath

from cited_engine import Block

log = logging.getLogger("bot")

MAX_BYTES = 4_000_000  # Vercel stops requests over 4.5 MB
MAX_PAGES = 60
MAX_TEXT = 300_000  # characters, about 100 pages
SECONDS, MEMORY = 20, 1_500_000_000
KINDS = {".pdf": "pdf", ".docx": "docx", ".html": "html", ".htm": "html"}


class BadFile(ValueError):
    """The message is shown to the person who uploaded the file."""


@dataclass(frozen=True)
class Parsed:
    title: str
    pages: int | None
    blocks: list[Block]


def clean(text: str) -> str:
    # A NUL can't be stored in Postgres
    return re.sub(r"\s+", " ", text.replace("\x00", "").replace("\xa0", " ")).strip()


def row_text(header: list[str], row: list[str]) -> str:
    """'Standard. Price: £3.95. Time: 3 days', because a bare row has lost its column names."""
    first, *rest = row
    pairs = [f"{h}: {c}" if h else c for h, c in zip(header[1:], rest, strict=False) if c]
    return ". ".join(x for x in (first, *pairs) if x)


def table_text(rows: list[list[str | None]]) -> str:
    rows = [[clean(c or "") for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if rows and all(len(r) == 2 for r in rows):  # names and values: nothing to label
        return "\n".join(": ".join(c for c in r if c) for r in rows)
    if len(rows) < 2:
        return "\n".join(row_text([""] * len(r), r) for r in rows)
    return "\n".join(row_text(rows[0], r) for r in rows[1:])


# ---------------------------------------------------------------- PDF


@dataclass
class Line:
    text: str
    size: float
    bold: bool
    top: float
    bottom: float
    page: int
    table: bool = False


def _lines(page, number: int) -> list[Line]:
    tables = page.find_tables()
    out = [Line(table_text(t.extract()), 0, False, t.bbox[1], t.bbox[3], number, True)
           for t in tables]
    words = [w for w in page.extract_words(extra_attrs=["fontname", "size"], use_text_flow=False)
             if not any(t.bbox[0] <= (w["x0"] + w["x1"]) / 2 <= t.bbox[2]
                        and t.bbox[1] <= (w["top"] + w["bottom"]) / 2 <= t.bbox[3]
                        for t in tables)]
    rows: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (w["bottom"], w["x0"])):
        if rows and abs(rows[-1][0]["bottom"] - w["bottom"]) < 3:
            rows[-1].append(w)
        else:
            rows.append([w])
    for r in rows:
        r.sort(key=lambda w: w["x0"])
        out.append(Line(clean(" ".join(w["text"] for w in r)), max(w["size"] for w in r),
                        all(re.search("bold|black|heavy", w["fontname"], re.I) for w in r),
                        min(w["top"] for w in r), max(w["bottom"] for w in r), number))
    return sorted((x for x in out if x.text), key=lambda x: x.top)


def _drop_running_lines(pages: list[list[Line]], height: float) -> list[Line]:
    """Remove headers, footers and page numbers: lines in the margins that repeat."""
    def key(x: Line) -> str:
        return re.sub(r"\d+", "0", x.text)

    def margin(x: Line) -> bool:
        return x.bottom < height * 0.09 or x.top > height * 0.91
    seen = Counter(k for p in pages for k in {key(x) for x in p if margin(x)})
    return [x for p in pages for x in p if not margin(x) or (
        seen[key(x)] < 2 and not re.fullmatch(r"(page )?\d+( (of|/) \d+)?", x.text, re.I))]


def read_pdf(data: bytes, fallback: str) -> Parsed:
    import pdfplumber
    from pdfminer.pdfdocument import PDFPasswordIncorrect

    try:
        doc = pdfplumber.open(io.BytesIO(data))
    except Exception as e:
        locked = isinstance(e, PDFPasswordIncorrect) or "Password" in repr(e)
        raise BadFile("This PDF is protected with a password. Remove it and try again." if locked
                      else "This file can't be opened as a PDF.") from None
    with doc:
        n = len(doc.pages)
        if n > MAX_PAGES:
            raise BadFile(f"This PDF has {n} pages. The demo takes up to {MAX_PAGES}.")
        if not n:
            raise BadFile("This PDF has no pages.")
        pages, height = [], float(doc.pages[0].height)
        for i, page in enumerate(doc.pages, 1):
            pages.append(_lines(page, i))
            page.close()
    lines = _drop_running_lines(pages, height)
    text = [x for x in lines if not x.table]
    if not text:
        raise BadFile("No text was found in this PDF. If it is a scan, it needs text recognition "
                      "(OCR) first.")
    sizes = Counter()
    for x in text:
        sizes[(round(x.size, 1), x.bold)] += len(x.text)
    body, body_bold = sizes.most_common(1)[0][0]

    def is_heading(x: Line) -> bool:
        if x.table or len(x.text) > 120 or not re.search(r"[^\W\d_]", x.text):
            return False
        return x.size > body * 1.12 or (x.bold and not body_bold and x.size >= body * 0.98
                                        and not x.text.endswith((".", ",", ";")))

    title, first = fallback, [x for x in text if x.page == 1]
    big = max((x.size for x in first), default=0)
    if big > body * 1.3:
        title_lines = [x for x in first if x.size == big][:3]
        title = " ".join(x.text for x in title_lines)
        lines = [x for x in lines if x not in title_lines]

    blocks, heading, para = [], "", []

    def flush():
        if para:
            blocks.append(Block(" ".join(x.text for x in para), heading, para[0].page))
            para.clear()

    last = None
    for x in lines:
        if x.table:
            flush()
            blocks.append(Block(x.text, heading, x.page))
        elif is_heading(x):
            flush()
            wraps = (last and is_heading(last) and last.page == x.page
                     and abs(last.size - x.size) < 0.2 and x.top - last.bottom < x.size * 0.5)
            heading = f"{heading} {x.text}" if wraps else x.text
        else:
            gap = para and (x.page != para[-1].page or x.top - para[-1].bottom > x.size * 0.7)
            if gap or re.match(r"[•▪●–-] |\d+[.)] ", x.text):
                flush()
            para.append(x)
        last = x
    flush()
    return Parsed(title, n, blocks)


# ---------------------------------------------------------------- Word


def read_docx(data: bytes, fallback: str) -> Parsed:
    import docx
    from docx.table import Table

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            # A tiny file can unpack to gigabytes
            if sum(i.file_size for i in z.infolist()) > 50_000_000:
                raise BadFile("This Word file is too large once unpacked.")
        doc = docx.Document(io.BytesIO(data))
    except BadFile:
        raise
    except Exception:
        raise BadFile("This file can't be opened as a Word document.") from None
    title, heading, blocks = "", "", []
    for item in doc.iter_inner_content():
        if isinstance(item, Table):
            text = table_text([[c.text for c in r.cells] for r in item.rows])
        else:
            text, style = clean(item.text), item.style.name if item.style else ""
            if text and style == "Title":
                title = title or text
                continue
            if text and style.startswith("Heading"):
                heading = text
                continue
        if text:
            blocks.append(Block(text, heading))
    return Parsed(title or clean(doc.core_properties.title or "") or fallback, None, blocks)


# ---------------------------------------------------------------- web pages


def read_html(data: bytes, fallback: str) -> Parsed:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(data, "html.parser")
    name = clean(soup.title.get_text()) if soup.title else ""
    for tag in soup(["script", "style", "noscript", "template", "nav", "footer", "aside", "form",
                     "svg", "iframe"]):
        tag.decompose()
    root = soup.find("main") or soup.find("article") or soup.body or soup
    title, heading, blocks, parts = "", "", [], ["p", "li", "pre", "blockquote", "table", "dt",
                                                 "dd", "h1", "h2", "h3", "h4"]
    for tag in root.find_all(parts):
        if tag.find_parent(["table", "li", "blockquote"]):
            continue  # already read with its parent
        text = (table_text([[c.get_text(" ") for c in r.find_all(["td", "th"])]
                            for r in tag.find_all("tr")])
                if tag.name == "table" else clean(tag.get_text(" ")))
        if not text:
            continue
        if tag.name == "h1" and not title:
            title = text
        elif tag.name[0] == "h":
            heading = text
        else:
            blocks.append(Block(text, heading))
    return Parsed(title or name or fallback, None, blocks)


# ---------------------------------------------------------------- the separate process

READERS = {"pdf": read_pdf, "docx": read_docx, "html": read_html}


def read(data: bytes, filename: str) -> Parsed:
    name = PurePath(filename.replace("\\", "/")).name
    kind = KINDS.get(PurePath(name).suffix.lower())
    if not kind:
        raise BadFile("Please use a PDF, a Word file (.docx) or a web page.")
    if len(data) > MAX_BYTES:
        raise BadFile(f"This file is larger than {MAX_BYTES // 1_000_000} MB.")
    try:
        done = subprocess.run([sys.executable, "-m", "bot.parsing", kind], input=data,
                              capture_output=True, timeout=SECONDS + 5,
                              env={"PYTHONIOENCODING": "utf-8",
                                   # Vercel keeps packages where a new Python wouldn't look
                                   "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)})
        if done.returncode:  # stopped by a limit, or our own setup is broken
            log.error("the file reader ended with %s: %s", done.returncode,
                      done.stderr.decode(errors="replace")[-300:])
        out = json.loads(done.stdout)
    except (subprocess.TimeoutExpired, json.JSONDecodeError):
        raise BadFile("This file is too complex to read.") from None
    if "error" in out:
        raise BadFile(out["error"])
    blocks = [Block(**b) for b in out["blocks"]]
    if not blocks:
        raise BadFile("No text was found in this file.")
    if sum(len(b.text) for b in blocks) > MAX_TEXT:
        raise BadFile("This file has too much text for the demo.")
    fallback = clean(re.sub(r"[-_]+", " ", PurePath(name).stem)) or "Document"
    return Parsed((out["title"] or fallback)[:200], out["pages"], blocks)


def main() -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (SECONDS, SECONDS))
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))  # it may not write files
    try:
        out = asdict(READERS[sys.argv[1]](sys.stdin.buffer.read(), ""))
    except BadFile as e:
        out = {"error": str(e)}
    except Exception:
        out = {"error": "This file is damaged or uses something the demo can't read."}
    sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    main()
