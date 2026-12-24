#!/usr/bin/env python3
"""Apply a translated scholarly apparatus to an already-built Reader DOCX.

``apparatus.attach`` enriches lectures before a book is built.  This module handles the
other common editorial situation: a styled, illustrated DOCX is already the baseline and
must retain its package, links, drawings, and typography while gaining detailed contents
and native Word footnotes.

The operation is deliberately conservative.  A note is anchored inline only when its
translated catchword occurs in exactly one paragraph and at exactly one position in that
paragraph.  Everything else is routed by the apparatus's German page windows and
referenced from an ``Editorial notes`` paragraph at the end of the correct lecture.  No
note is silently dropped, and a JSON report records every placement.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from lxml import etree

from rsarchive import apparatus, docxpackage


W = docxpackage.W
XML = "http://www.w3.org/XML/1998/namespace"
NS = {"w": W}


def q(tag: str) -> str:
    return "{%s}%s" % (W, tag)


def _text(paragraph) -> str:
    return "".join(paragraph.xpath(".//w:t/text()", namespaces=NS))


def _style(paragraph) -> str:
    values = paragraph.xpath("./w:pPr/w:pStyle/@w:val", namespaces=NS)
    return values[0] if values else ""


def _sha256(path: os.PathLike | str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run(parent, text: str = "", *, italic: bool = False, style: str = ""):
    run = docxpackage.add(parent, "r")
    if italic or style:
        rpr = docxpackage.add(run, "rPr")
        if style:
            docxpackage.add(rpr, "rStyle", val=style)
        if italic:
            docxpackage.add(rpr, "i")
            docxpackage.add(rpr, "iCs")
    if text:
        node = docxpackage.add(run, "t", attrib={"{%s}space" % XML: "preserve"})
        node.text = text
    return run


def _summary_paragraph(text: str, *, italic: bool = False):
    paragraph = etree.Element(q("p"))
    ppr = docxpackage.add(paragraph, "pPr")
    docxpackage.add(ppr, "keepLines")
    docxpackage.add(ppr, "spacing", before="0", after="150", line="248", lineRule="auto")
    docxpackage.add(ppr, "ind", left="180", right="120")
    run = _run(paragraph, apparatus.strip_emphasis(text), italic=italic)
    rpr = run.find(q("rPr"))
    if rpr is None:
        rpr = docxpackage.add(run, "rPr")
    docxpackage.add(rpr, "sz", val="18")
    docxpackage.add(rpr, "szCs", val="18")
    return paragraph


def _editorial_markers(ids: Iterable[int]):
    paragraph = etree.Element(q("p"))
    ppr = docxpackage.add(paragraph, "pPr")
    docxpackage.add(ppr, "keepLines")
    docxpackage.add(ppr, "spacing", before="120", after="120")
    docxpackage.add(ppr, "jc", val="left")
    _run(paragraph, "Editorial notes: ", italic=True)
    for index, fid in enumerate(ids):
        if index:
            _run(paragraph, " ")
        ref = _run(paragraph, style="FootnoteReference")
        docxpackage.add(ref, "footnoteReference", id=str(fid))
    return paragraph


def _before_chapter_break(heading):
    """Return the node before which trailing notes belong.

    Reader baselines may start a chapter with a dedicated empty paragraph containing a
    page break instead of ``pageBreakBefore`` on the heading.  A marker inserted directly
    before the heading would then become the first paragraph of the *new* chapter page.
    Walk back over those break paragraphs so the notes remain with the lecture they cite.
    """
    target = heading
    previous = target.getprevious()
    while (previous is not None and previous.tag == q("p")
           and previous.xpath(".//w:br[@w:type='page']", namespaces=NS)):
        target = previous
        previous = target.getprevious()
    return target


def _normalize_chapter_breaks(headings: Iterable) -> int:
    """Replace dedicated break paragraphs with ``pageBreakBefore`` on headings.

    A break-only paragraph can spill onto a new page when the preceding lecture ends at
    the bottom margin and then force the heading onto yet another page, leaving a blank
    numbered page.  The heading property expresses the same intent without that edge
    case and keeps trailing editorial markers on the preceding page.
    """
    changed = 0
    for heading in headings:
        previous = heading.getprevious()
        if (previous is None or previous.tag != q("p") or _text(previous).strip()
                or not previous.xpath(".//w:br[@w:type='page']", namespaces=NS)
                or previous.xpath(".//w:drawing|.//w:pict|.//w:object", namespaces=NS)):
            continue
        heading.getparent().remove(previous)
        ppr = heading.find(q("pPr"))
        if ppr is None:
            ppr = docxpackage.add(heading, "pPr")
        docxpackage.put(ppr, "pageBreakBefore")
        changed += 1
    return changed


def _footnote(fid: int, note: apparatus.Note):
    footnote = etree.Element(q("footnote"), {q("id"): str(fid)})
    paragraph = docxpackage.add(footnote, "p")
    ppr = docxpackage.add(paragraph, "pPr")
    docxpackage.add(ppr, "pStyle", val="FootnoteText")
    ref = _run(paragraph, style="FootnoteReference")
    docxpackage.add(ref, "footnoteRef")
    _run(paragraph, " ")
    text = ("%s: %s" % (note.lemma, note.text)).strip(" :")
    for source_run in apparatus.emphasis_runs(text):
        _run(paragraph, source_run.text, italic=source_run.kind == "ital")
    return footnote


def _probe_spans(text: str, probe: str) -> list[tuple[int, int]]:
    """Return punctuation-tolerant, whole-word spans for a successful probe."""
    words = re.findall(r"[A-Za-z0-9]+", probe)
    if not words:
        return []
    middle = r"[\W_]+"
    pattern = r"(?<![A-Za-z0-9])" + middle.join(re.escape(word) for word in words)
    pattern += r"(?![A-Za-z0-9])"
    return [(match.start(), match.end()) for match in re.finditer(pattern, text, re.I)]


def _paragraph_match(paragraph, lemma: str) -> Optional[tuple[int, int]]:
    body = _text(paragraph)
    probe = apparatus.find_anchor(body, lemma)
    if probe is None:
        return None
    spans = _probe_spans(body, probe)
    return spans[0] if len(spans) == 1 else None


def _simple_text_run(run) -> bool:
    return all(child.tag in {q("rPr"), q("t")} for child in run)


def _reference_run(fid: int):
    run = etree.Element(q("r"))
    rpr = docxpackage.add(run, "rPr")
    docxpackage.add(rpr, "rStyle", val="FootnoteReference")
    docxpackage.add(run, "footnoteReference", id=str(fid))
    return run


def _insert_reference(paragraph, end: int, fid: int) -> bool:
    """Insert a native footnote reference at character offset ``end``.

    Splitting is attempted only for a plain text run.  A match that ends inside a field,
    drawing, hyperlink, or otherwise complex run is left for the safe collected-notes
    fallback rather than risking damage to the baseline document.
    """
    offset = 0
    for node in paragraph.xpath(".//w:t", namespaces=NS):
        value = node.text or ""
        stop = offset + len(value)
        if end <= stop:
            run = node.getparent()
            if run.tag != q("r") or not _simple_text_run(run):
                return False
            local = end - offset
            if local < 0:
                return False
            parent = run.getparent()
            position = parent.index(run)
            if local == len(value):
                parent.insert(position + 1, _reference_run(fid))
                return True
            before, after = value[:local], value[local:]
            node.text = before
            suffix = copy.deepcopy(run)
            suffix_texts = suffix.xpath("./w:t", namespaces=NS)
            if len(suffix_texts) != 1:
                return False
            suffix_texts[0].text = after
            parent.insert(position + 1, _reference_run(fid))
            parent.insert(position + 2, suffix)
            return True
        offset = stop
    return False


def _replace_exact(paragraphs: list, old: str, new: str) -> int:
    hits = []
    for paragraph in paragraphs:
        for node in paragraph.xpath(".//w:t", namespaces=NS):
            if old in (node.text or ""):
                hits.append(node)
    if len(hits) != 1:
        raise ValueError("exact replacement source must occur once in one text run: %r (%d hits)"
                         % (old, len(hits)))
    hits[0].text = (hits[0].text or "").replace(old, new, 1)
    return 1


def _date_key(text: str) -> str:
    match = re.search(
        r"(January|February|March|April|May|June|July|August|September|October|November|"
        r"December)\s+(\d{1,2}),\s+(\d{4})", text)
    if not match:
        return ""
    months = {name: i for i, name in enumerate(
              ("January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December"), 1)}
    return "%s-%02d-%02d" % (match.group(3), months[match.group(1)], int(match.group(2)))


@dataclass
class Placement:
    lecture: int
    page: int
    lemma: str
    mode: str
    footnote_id: int


@dataclass
class ApplyReport:
    source: str
    output: str
    source_sha256: str
    output_sha256: str = ""
    summaries: int = 0
    notes: int = 0
    anchored: int = 0
    collected: int = 0
    corrections: int = 0
    placements: list[Placement] = field(default_factory=list)
    altered_parts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["placements"] = [asdict(item) for item in self.placements]
        return data


def apply(source: os.PathLike | str, apparatus_path: os.PathLike | str,
          output: os.PathLike | str, *, report_path: os.PathLike | str | None = None,
          replacements: Iterable[tuple[str, str]] = (), source_note: str = "",
          overwrite: bool = False) -> ApplyReport:
    """Apply contents summaries and notes to ``source`` and write a separate ``output``."""
    source = Path(source)
    apparatus_path = Path(apparatus_path)
    output = Path(output)
    if source.resolve() == output.resolve():
        raise ValueError("output must differ from the source DOCX")
    if output.exists() and not overwrite:
        raise FileExistsError(output)
    replacements = tuple(replacements)

    order, infos, parts = docxpackage.read(source)
    required = {"word/document.xml", "word/footnotes.xml", "word/styles.xml"}
    missing = sorted(required - parts.keys())
    if missing:
        raise ValueError("source lacks required Reader parts: " + ", ".join(missing))
    styles = etree.fromstring(parts["word/styles.xml"])
    style_ids = set(styles.xpath("//w:style/@w:styleId", namespaces=NS))
    absent_styles = {"FootnoteText", "FootnoteReference"} - style_ids
    if absent_styles:
        raise ValueError("source lacks required styles: " + ", ".join(sorted(absent_styles)))

    root = etree.fromstring(parts["word/document.xml"])
    body = root.find(".//" + q("body"))
    paragraphs = body.xpath("./w:p", namespaces=NS)
    headings = [p for p in paragraphs if _style(p) == "Heading1"]
    contents_headings = [p for p in headings if _text(p).strip() == "Contents"]
    lectures = [p for p in headings if _text(p).strip() != "Contents"]
    if len(contents_headings) != 1:
        raise ValueError("expected exactly one Heading1 paragraph named Contents")

    ap = apparatus.parse_file(apparatus_path)
    if len(ap.contents) != len(lectures):
        raise ValueError("apparatus has %d contents entries but DOCX has %d lectures"
                         % (len(ap.contents), len(lectures)))

    contents_heading = contents_headings[0]
    contents_entries = []
    sibling = contents_heading.getnext()
    while sibling is not None and not (sibling.tag == q("p") and _style(sibling) == "Heading1"):
        if sibling.tag == q("p") and _text(sibling).strip():
            contents_entries.append(sibling)
        sibling = sibling.getnext()
    if len(contents_entries) != len(ap.contents):
        raise ValueError("apparatus has %d contents entries but DOCX contents has %d"
                         % (len(ap.contents), len(contents_entries)))
    if any(entry.summary and entry.summary in _text(root) for entry in ap.contents):
        raise ValueError("one or more apparatus summaries already appear in the DOCX")

    # Validate lecture order by date wherever the baseline supplies a LectureDate.
    for index, (heading, entry) in enumerate(zip(lectures, ap.contents), 1):
        date = ""
        sibling = heading.getnext()
        while sibling is not None and not (sibling.tag == q("p") and _style(sibling) == "Heading1"):
            if sibling.tag == q("p") and _style(sibling) == "LectureDate":
                date = _date_key(_text(sibling))
                break
            sibling = sibling.getnext()
        if date and entry.date_iso and date != entry.date_iso:
            raise ValueError("lecture %d date mismatch: DOCX %s, apparatus %s"
                             % (index, date, entry.date_iso))

    _normalize_chapter_breaks(lectures)

    for paragraph, entry in zip(contents_entries, ap.contents):
        paragraph.addnext(_summary_paragraph(entry.summary))
    if source_note:
        # ``addnext`` on the last original entry places this after its newly inserted
        # summary only when called on that summary, not on the entry itself.
        last_summary = contents_entries[-1].getnext()
        last_summary.addnext(_summary_paragraph(source_note, italic=True))

    # Recompute lecture paragraph groups after inserting the summaries.
    paragraphs = body.xpath("./w:p", namespaces=NS)
    lectures = [p for p in paragraphs if _style(p) == "Heading1" and _text(p).strip() != "Contents"]
    groups = []
    for heading in lectures:
        group = []
        sibling = heading.getnext()
        while sibling is not None and not (sibling.tag == q("p") and _style(sibling) == "Heading1"):
            if sibling.tag == q("p"):
                group.append(sibling)
            sibling = sibling.getnext()
        groups.append(group)

    for old, new in replacements:
        _replace_exact([p for group in groups for p in group], old, new)

    footnotes = etree.fromstring(parts["word/footnotes.xml"])
    existing_ids = [int(value) for value in footnotes.xpath("./w:footnote/@w:id", namespaces=NS)
                    if value.lstrip("-").isdigit() and int(value) > 0]
    next_id = max(existing_ids, default=0) + 1
    windows = apparatus.page_windows(ap.contents)
    report = ApplyReport(source=str(source.resolve()), output=str(output.resolve()),
                         source_sha256=_sha256(source), summaries=len(ap.contents),
                         notes=len(ap.notes), corrections=len(replacements))

    for lecture_index, group in enumerate(groups):
        lo, hi, entry = windows[lecture_index]
        notes = [note for note in ap.notes
                 if lo <= note.page <= hi and apparatus.same_volume(note.ga, entry.ga)]
        collected = []
        for note in notes:
            fid = next_id
            next_id += 1
            matches = []
            for paragraph in group:
                span = _paragraph_match(paragraph, note.lemma)
                if span is not None:
                    matches.append((paragraph, span))
            mode = "collected"
            if len(matches) == 1 and _insert_reference(matches[0][0], matches[0][1][1], fid):
                mode = "anchored"
                report.anchored += 1
            else:
                collected.append(fid)
                report.collected += 1
            docxpackage.insert(footnotes, _footnote(fid, note))
            report.placements.append(Placement(lecture=lecture_index + 1, page=note.page,
                                               lemma=note.lemma, mode=mode, footnote_id=fid))
        if collected:
            heading = lectures[lecture_index]
            next_heading = lectures[lecture_index + 1] if lecture_index + 1 < len(lectures) else None
            marker = _editorial_markers(collected)
            if next_heading is not None:
                _before_chapter_break(next_heading).addprevious(marker)
            else:
                sectpr = body.find(q("sectPr"))
                if sectpr is not None:
                    sectpr.addprevious(marker)
                else:
                    body.append(marker)

    replacements_xml = {
        "word/document.xml": etree.tostring(root, xml_declaration=True, encoding="UTF-8",
                                             standalone=True),
        "word/footnotes.xml": etree.tostring(footnotes, xml_declaration=True, encoding="UTF-8",
                                              standalone=True),
    }
    source_parts = dict(parts)
    parts.update(replacements_xml)
    report.altered_parts = sorted(replacements_xml)
    docxpackage.write(output, parts, order, infos, baseline=source_parts)
    report.output_sha256 = _sha256(output)

    if report_path:
        path = Path(report_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    return report
