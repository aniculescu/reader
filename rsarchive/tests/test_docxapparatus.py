"""Finished-DOCX apparatus application is conservative and preserves the baseline."""
from __future__ import annotations

import hashlib
import tempfile
import unittest
import zipfile
from pathlib import Path

from lxml import etree

from rsarchive import docxapparatus
from rsarchive.tests.test_docxpackage import MAIN, WML, W_NS, ct, rels


DOC_HEAD = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="%s"><w:body>' % W_NS)
DOC_TAIL = '<w:sectPr><w:pgSz w:w="8391" w:h="11906"/></w:sectPr></w:body></w:document>'
STYLES = ('<w:styles xmlns:w="%s">'
          '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/></w:style>'
          '<w:style w:type="paragraph" w:styleId="LectureDate"><w:name w:val="Lecture Date"/></w:style>'
          '<w:style w:type="paragraph" w:styleId="FootnoteText"><w:name w:val="footnote text"/></w:style>'
          '<w:style w:type="character" w:styleId="FootnoteReference"><w:name w:val="footnote reference"/></w:style>'
          '</w:styles>' % W_NS)
FOOTNOTES = ('<w:footnotes xmlns:w="%s">'
             '<w:footnote w:type="separator" w:id="-1"><w:p/></w:footnote>'
             '</w:footnotes>' % W_NS)


def paragraph(text: str, style: str = "") -> str:
    ppr = '<w:pPr><w:pStyle w:val="%s"/></w:pPr>' % style if style else ""
    return '<w:p>%s<w:r><w:t>%s</w:t></w:r></w:p>' % (ppr, text)


def fixture(path: Path, body_texts: list[str]) -> None:
    body = [paragraph("Contents", "Heading1"), paragraph("First Lecture — April 9, 1920 1"),
            paragraph("First Lecture", "Heading1"),
            paragraph("April 9, 1920 in Dornach", "LectureDate")]
    body.extend(paragraph(text) for text in body_texts)
    parts = {
        "[Content_Types].xml": ct(
            ("word/document.xml", MAIN), ("word/styles.xml", WML + "styles+xml"),
            ("word/footnotes.xml", WML + "footnotes+xml")),
        "_rels/.rels": rels(("rId1", "officeDocument", "word/document.xml")),
        "word/document.xml": (DOC_HEAD + "".join(body) + DOC_TAIL).encode(),
        "word/_rels/document.xml.rels": rels(
            ("rId1", "styles", "styles.xml"), ("rId2", "footnotes", "footnotes.xml")),
        "word/styles.xml": STYLES.encode(),
        "word/footnotes.xml": FOOTNOTES.encode(),
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as package:
        for name, value in parts.items():
            package.writestr(name, value)


def apparatus_file(path: Path) -> None:
    path.write_text(
        "# Rudolf Steiner, GA 201\n\n# Contents\n\n"
        "### First Lecture, Dornach, April 9, 1920 - p. 11\n\n"
        "A detailed summary.\n\n# Notes\n\n## Notes on the Text\n\n"
        "### To page 11\n\n**Kant:** A biographical note.\n",
        encoding="utf-8")


class ApplyTest(unittest.TestCase):
    def test_collected_marker_stays_before_a_dedicated_chapter_page_break(self):
        root = etree.fromstring(
            ('<w:body xmlns:w="%s"><w:p><w:r><w:t>Body</w:t></w:r></w:p>'
             '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'
             '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>'
             '<w:r><w:t>Next</w:t></w:r></w:p></w:body>') % W_NS)
        heading = root[-1]
        target = docxapparatus._before_chapter_break(heading)
        self.assertIs(target, root[1])

    def test_dedicated_break_becomes_heading_page_break_before(self):
        root = etree.fromstring(
            ('<w:body xmlns:w="%s"><w:p><w:r><w:t>Body</w:t></w:r></w:p>'
             '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'
             '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>'
             '<w:r><w:t>Next</w:t></w:r></w:p></w:body>') % W_NS)
        heading = root[-1]
        self.assertEqual(docxapparatus._normalize_chapter_breaks([heading]), 1)
        self.assertEqual(len(root), 2)
        self.assertEqual(heading.xpath("count(./w:pPr/w:pageBreakBefore)",
                                       namespaces={"w": W_NS}), 1.0)

    def test_adds_summary_and_anchored_native_footnote_without_changing_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            source, output, notes = tmp / "source.docx", tmp / "output.docx", tmp / "notes.md"
            fixture(source, ["Kant taught here."])
            apparatus_file(notes)
            before = hashlib.sha256(source.read_bytes()).hexdigest()

            report = docxapparatus.apply(source, notes, output)

            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), before)
            self.assertEqual((report.summaries, report.anchored, report.collected), (1, 1, 0))
            with zipfile.ZipFile(output) as package:
                document = etree.fromstring(package.read("word/document.xml"))
                footnotes = etree.fromstring(package.read("word/footnotes.xml"))
            ns = {"w": W_NS}
            self.assertIn("A detailed summary.", "".join(document.xpath("//w:t/text()", namespaces=ns)))
            self.assertEqual(document.xpath("count(//w:footnoteReference)", namespaces=ns), 1.0)
            self.assertIn("Kant: A biographical note.",
                          "".join(footnotes.xpath("//w:t/text()", namespaces=ns)))

    def test_repeated_catchword_is_collected_at_lecture_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            source, output, notes = tmp / "source.docx", tmp / "output.docx", tmp / "notes.md"
            fixture(source, ["Kant taught here.", "Kant wrote there."])
            apparatus_file(notes)

            report = docxapparatus.apply(source, notes, output)

            self.assertEqual((report.anchored, report.collected), (0, 1))
            with zipfile.ZipFile(output) as package:
                document = etree.fromstring(package.read("word/document.xml"))
            self.assertIn("Editorial notes:", "".join(document.xpath("//w:t/text()", namespaces={"w": W_NS})))

    def test_refuses_to_overwrite_the_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            source, notes = tmp / "source.docx", tmp / "notes.md"
            fixture(source, ["Kant taught here."])
            apparatus_file(notes)
            with self.assertRaisesRegex(ValueError, "output must differ"):
                docxapparatus.apply(source, notes, source)


if __name__ == "__main__":
    unittest.main()
