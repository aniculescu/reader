"""
rsarchive.contents — page numbers for a contents page, taken from Word's own render.

:func:`rsarchive.illustrations.add_contents` writes each entry as a link to a bookmark on
its chapter heading, a dot leader, and an empty page-number run. Only Word's pagination
knows the numbers, so this module:

1. renders the document with Word (:mod:`rsarchive.wordpdf`), or reads a PDF you
   already have;
2. finds the page each chapter starts on. A chapter starts on the first page after the
   previous chapter's whose text begins with its heading, followed by a space or the
   end of the text. That keeps "Apocalypse I" off the "Apocalypse II" page and a body
   line that happens to begin with a title off the count;
3. writes the numbers into the entries.

Markdown headings can occur anywhere on a page. For those builds, the contents links
in the rendered PDF identify the headings, even when several share a page.
Filling in numbers can move text across pages, so :func:`fill_pages` renders again
until two renders agree.

It works on any contents whose entries link to bookmarked Heading1s, including the
GA-170 edition's. PDF page *n* is printed page *n*: one section, numbered from 1, as the
template has it.

The lecture text search needs ``pypdf``, and the linked PDF path needs PyMuPDF::

    uv run --with pypdf python -m rsarchive.cli contents-pages BOOK.docx [--pdf BOOK.pdf]
"""

from __future__ import annotations

import html
import re
import unicodedata
import zipfile
from typing import Callable, Dict, List, Optional, Tuple
from xml.etree import ElementTree as ET

from rsarchive.illustrations import (
    CONTENTS_BOOKMARK, _repackage_byte_for_byte, contents_folio_markup, para_text, text_area_emu,
)

_P = re.compile(r"<w:p\b.*?</w:p>", re.S)
_ANCHOR = re.compile(r'<w:hyperlink\b[^>]*\bw:anchor="([^"]+)"')
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_GENERATED = re.compile(re.escape(CONTENTS_BOOKMARK.split("%")[0]) + r"\d+\Z")


def _norm(s: str) -> str:
    """Compare as Word printed it: compatibility forms (ligatures) folded, a word broken
    at a line-end hyphen rejoined, whitespace collapsed."""
    s = unicodedata.normalize("NFKC", html.unescape(s))
    s = re.sub(r"-\s+", "-", s)
    return re.sub(r"\s+", " ", s).strip()


def entries(doc: str) -> List[Tuple[str, str]]:
    """``[(bookmark, heading text)]`` for every contents link to a bookmarked Heading1,
    in contents order."""
    heads: Dict[str, str] = {}
    for p in _P.findall(doc):
        if 'w:val="Heading1"' not in p:
            continue
        for name in re.findall(r'<w:bookmarkStart\b[^>]*\bw:name="([^"]+)"', p):
            heads[name] = _norm(para_text(p))
    out, seen = [], set()
    for p in _P.findall(doc):
        for name in _ANCHOR.findall(p):
            if name in heads and name not in seen and 'w:val="Heading1"' not in p:
                out.append((name, heads[name]))
                seen.add(name)
    return out


def page_texts(pdf: str) -> List[str]:
    """Each PDF page's text, normalised, with a leading page number (the footer, when
    the extractor reads it first) removed."""
    import logging
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    from pypdf import PdfReader

    return [re.sub(r"^\d+\s+", "", _norm(page.extract_text() or ""))
            for page in PdfReader(pdf).pages]


def find_pages(texts: List[str], headings: List[Tuple[str, str]]) -> Dict[str, int]:
    """``{bookmark: printed page}``. Chapters are searched in order, each after the
    previous one's page. Raises ``LookupError`` naming any heading not found."""
    out: Dict[str, int] = {}
    after = 0
    missing = []
    for name, heading in headings:
        hit = next((i for i in range(after, len(texts))
                    if texts[i] == heading or texts[i].startswith(heading + " ")), None)
        if hit is None:
            missing.append(heading)
            continue
        out[name] = hit + 1
        after = hit + 1
    if missing:
        raise LookupError("no page starts with: " + "; ".join(missing))
    return out


def _linked_rows(doc: str) -> list[tuple[str, str, str]]:
    headings = dict(entries(doc))
    rows = []
    for paragraph in _P.findall(doc):
        link = _ANCHOR.search(paragraph)
        if not link or not _GENERATED.fullmatch(link[1]) or link[1] not in headings:
            continue
        label, _, _ = paragraph.partition("</w:hyperlink>")
        label = label[link.start():]
        rows.append((link[1], _norm(para_text(label)), headings[link[1]]))
    if not rows:
        raise LookupError("no Reader contents entries in the DOCX")
    if len({anchor for anchor, _, _ in rows}) != len(rows):
        raise ValueError("Reader contents bookmarks occur in more than one contents link")

    sections = list(ET.fromstring(doc).iter(_W + "sectPr"))
    numbering = sections[0].find(_W + "pgNumType") if len(sections) == 1 else None
    if len(sections) != 1 or (numbering is not None and (
        numbering.get(_W + "start", "1") != "1"
        or numbering.get(_W + "fmt", "decimal") != "decimal"
        or numbering.get(_W + "chapStyle") is not None
    )):
        raise ValueError("linked contents pagination requires one section numbered from 1")
    return rows


def _printed_folio(text, boxes, last_index: int) -> int | None:
    """Read the number to the right of the last line of the clickable label."""
    label = boxes[last_index]
    baseline = (label.y0 + label.y1) / 2
    right = sorted((box.x0, char) for char, box in zip(text, boxes, strict=True)
                   if box.y0 <= baseline <= box.y1 and box.x0 >= label.x1 - .75)
    value = "".join(char for _, char in right).lstrip(".·")
    return int(value) if value.isdecimal() else None


def linked_pages(path: str, doc: str) -> tuple[dict[str, int], dict[str, int | None]]:
    """Resolve each Reader contents entry and read any printed number in a Word PDF.

    Locate the labels in contents order, require their glyphs to be covered by
    internal links, then check the linked coordinates against the heading text.
    """
    from rsarchive.pdf_links import _landing_ok, _normalize, _page_glyphs

    try:
        import pymupdf
    except ImportError as exc:
        raise RuntimeError("linked contents need PyMuPDF (uv run --extra edition)") from exc

    rows = _linked_rows(doc)
    expected, printed = {}, {}
    with pymupdf.open(path) as pdf:
        if not pdf.is_pdf or pdf.needs_pass:
            raise ValueError("provide a readable, unencrypted Word PDF")
        first_destination = len(pdf)
        previous = (-1, -1.0)
        row = 0
        in_contents = False
        glyphs = {}

        def page_glyphs(index):
            if index not in glyphs:
                glyphs[index] = _page_glyphs(pdf[index], pymupdf)
            return glyphs[index]

        for index in range(len(pdf)):
            if index >= first_destination or row == len(rows):
                break
            page = pdf[index]
            text, boxes = page_glyphs(index)
            cursor = 0
            if not in_contents:
                # The generated heading is a standalone line. Ignore earlier cover,
                # title and preface text, even when they contain chapter names.
                headings = [rect for rect in page.search_for("Contents")
                            if any(line.strip() == "Contents"
                                   for line in page.get_textbox(rect + (0, -1, 0, 1)).splitlines())]
                if not headings:
                    continue
                in_contents = True
                cursor = next((i for i, box in enumerate(boxes)
                               if box.y0 >= headings[0].y1 - 1), len(boxes))
            links = [link for link in page.get_links() if link.get("from") is not None]
            while row < len(rows):
                anchor, label, heading = rows[row]
                label_text = _normalize(label)
                start = text.find(label_text, cursor)
                if not label_text or start < 0:
                    break
                end = start + len(label_text)
                destinations = set()
                for box in boxes[start:end]:
                    center = (box.tl + box.br) / 2
                    hits = [link for link in links if link["from"].contains(center)]
                    if not hits or any(link["kind"] != pymupdf.LINK_GOTO for link in hits):
                        raise LookupError(f"{label!r}: contents text has no internal link in the PDF")
                    for hit in hits:
                        dest, point = hit.get("page", -1), hit.get("to")
                        if not index < dest < len(pdf) or not isinstance(point, pymupdf.Point):
                            raise LookupError(f"{label!r}: invalid contents destination in the PDF")
                        destinations.add((dest, point.x, point.y))
                target = re.compile(re.escape(_normalize(heading)))
                for dest, x, y in destinations:
                    target_text, target_boxes = page_glyphs(dest)
                    if not any(_landing_ok(pymupdf.Point(x, y), target_boxes[m.start()], "text")
                               for m in target.finditer(target_text)):
                        raise LookupError(f"{label!r}: link does not land at {heading!r} in the PDF")
                pages = {dest for dest, _, _ in destinations}
                if len(pages) != 1:
                    raise LookupError(f"{label!r}: contents link goes to different pages")
                dest = pages.pop()
                order = (dest, min(y for _, _, y in destinations))
                if order <= previous:
                    raise LookupError(f"{label!r}: contents destinations are out of heading order")
                previous = order
                first_destination = min(first_destination, dest)
                expected[anchor] = dest + 1
                printed[anchor] = _printed_folio(text, boxes, end - 1)
                cursor = end
                row += 1
        if row < len(rows):
            raise LookupError(f"could not find contents entry {rows[row][1]!r} in the Word PDF")
    return expected, printed


def set_pages(doc: str, pages: Dict[str, int], *, add_slots: bool = False) -> Tuple[str, int]:
    """Write ``pages`` into the contents entries' page-number runs (the last text run
    after the link). Returns the new document and how many numbers changed."""
    changed = 0

    def fill(m: "re.Match") -> str:
        nonlocal changed
        p = m.group(0)
        a = _ANCHOR.search(p)
        if not a or a.group(1) not in pages or "</w:hyperlink>" not in p:
            return p
        head, tail = p.rsplit("</w:hyperlink>", 1)
        new = str(pages[a.group(1)])
        if add_slots and re.fullmatch(r"\s*</w:p>", tail):
            tab, folio = contents_folio_markup(text_area_emu(doc)[0] // 635, new)
            head, count = re.subn(r"<w:pPr>(?=<w:spacing\b)", "<w:pPr>" + tab, head, count=1)
            if not count:
                raise ValueError(f"cannot add a folio to contents entry {a.group(1)}")
            changed += 1
            return head + "</w:hyperlink>" + folio + tail
        runs = list(re.finditer(r"(<w:t\b[^>]*>)([^<]*)(</w:t>)", tail))
        if not runs:
            if add_slots:
                raise ValueError(f"no folio slot for contents entry {a.group(1)}")
            return p
        last = runs[-1]
        if last.group(2) == new:
            return p
        changed += 1
        tail = (tail[:last.start()] + last.group(1) + new + last.group(3)
                + tail[last.end():])
        return head + "</w:hyperlink>" + tail

    return _P.sub(fill, doc), changed


def _discard_render(pdf: str) -> None:
    """Remove an intermediate Word render and its run folder (``word-pdf-*``)."""
    import os
    try:
        os.remove(pdf)
        folder = os.path.dirname(pdf)
        if os.path.basename(folder).startswith("word-pdf-"):
            os.rmdir(folder)
    except OSError:
        pass


def fill_pages(docx: str, pdf: Optional[str] = None, out: Optional[str] = None,
               render: Optional[Callable] = None, rounds: int = 3,
               log=print, *, linked: bool = False, check: bool = False) -> Dict[str, int]:
    """Fill the contents page numbers of ``docx`` (in place, or into ``out``).

    With ``pdf``, read that render once. Otherwise render with Word, fill, and render
    again until the numbers stop changing, at most ``rounds`` renders. Linked mode
    also checks the printed numbers on the final render. ``check`` verifies an
    existing proof without modifying the document. Returns ``{bookmark: page}``.
    """
    if rounds < 1:
        raise ValueError("at least one render is required")
    if check and (not linked or out):
        raise ValueError("--check requires linked contents and does not write a DOCX")
    target = out or docx
    if out:
        import shutil
        shutil.copy2(docx, out)
    if render is None:
        from rsarchive.wordpdf import word_pdf as render
    with zipfile.ZipFile(target) as z:
        headings = entries(z.read("word/document.xml").decode("utf-8"))
    if not headings:
        raise LookupError("no contents entries link to bookmarked headings in %s" % docx)

    pages: Dict[str, int] = {}
    for n in range(1, (1 if pdf else rounds) + 1):
        with zipfile.ZipFile(target) as z:
            doc = z.read("word/document.xml").decode("utf-8")
        source = pdf or str(render(target))
        try:
            if linked:
                pages, printed = linked_pages(source, doc)
            else:
                pages = find_pages(page_texts(source), headings)
                printed = {}
        finally:
            if not pdf:
                _discard_render(source)
        new_doc, changed = set_pages(doc, pages, add_slots=linked)
        log("render %d: %d contents entries found, %d page numbers to update"
            % (n, len(pages), changed))
        if check or (linked and not pdf and not changed):
            if changed or printed != pages:
                raise ValueError("printed contents numbers do not match their Word PDF destinations")
        if not changed:
            break
        _repackage_byte_for_byte(target, target,
                                 changed={"word/document.xml": new_doc.encode("utf-8")})
    else:
        if not pdf:
            if linked:
                raise ValueError("contents page numbers did not stabilize after %d Word renders" % rounds)
            log("warning: page numbers still changing after %d renders" % rounds)
    return pages


__all__ = ["entries", "page_texts", "find_pages", "set_pages", "fill_pages"]
