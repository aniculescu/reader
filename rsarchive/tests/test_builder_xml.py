"""The XML rsarchive's docx builders write is schema-ordered to begin with.

Hermetic: fragments are checked in memory, and the repackage test uses a temp dir.
Word rejects children out of wml.xsd order. These tests make a builder regression
fail here, under the builder's name, instead of surfacing as a Word error.
"""
from __future__ import annotations

import os
import re
import tempfile
import unittest
import zipfile

from rsarchive import docxbuild, docxpackage, illustrations
from rsarchive.models import RUN_FOOTNOTE, RUN_ITALIC, RUN_TEXT, Run

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
DOC_HEAD = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<w:document xmlns:w="%s" xmlns:r="http://schemas.openxmlformats.org/officeDocument/'
            '2006/relationships" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/'
            'wordprocessingDrawing"><w:body>' % W_NS)
DOC_TAIL = '<w:sectPr><w:pgSz w:w="8391" w:h="11906"/></w:sectPr></w:body></w:document>'
PACKAGE = {
    "[Content_Types].xml": ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
                            'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                            '<Override PartName="/word/document.xml" ContentType="application/vnd.'
                            'openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                            '<Override PartName="/word/styles.xml" ContentType="application/vnd.'
                            'openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>').encode(),
    "_rels/.rels": ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                    'relationships/officeDocument" Target="word/document.xml"/></Relationships>').encode(),
    "word/_rels/document.xml.rels": ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                                     '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                                     'relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats'
                                     '.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                                     '</Relationships>').encode(),
    "word/document.xml": (DOC_HEAD + "<w:p/>" + DOC_TAIL).encode(),
    "word/styles.xml": ('<w:styles xmlns:w="%s"/>' % W_NS).encode(),
}


class FragmentTest(unittest.TestCase):
    def assertSchemaOrdered(self, fragment):
        found = docxpackage.problems({"word/document.xml": (DOC_HEAD + fragment + DOC_TAIL).encode()})
        self.assertEqual(found, [], fragment[:120])

    def test_lecture_opening(self):
        for fragment in (docxbuild.build_pagebreak(), docxbuild.build_heading("Lecture 1"),
                         docxbuild.build_heading("Lecture 2", page_break=True),
                         docxbuild.build_subtitle1_ga(1, 15, "170", "The Riddle of Humanity"),
                         docxbuild.build_subtitle_line2("29 July 1916", "Dornach"),
                         docxbuild.build_ornament(900000001, 900000002)):
            self.assertSchemaOrdered(fragment)

    def test_lecture_text(self):
        runs = [Run(kind=RUN_TEXT, text="Plain, "), Run(kind=RUN_ITALIC, text="italic"),
                Run(kind=RUN_FOOTNOTE, footnote_ref=1)]
        self.assertSchemaOrdered(docxbuild.build_body_paragraph(runs, {1: 7}))
        self.assertSchemaOrdered(docxbuild.build_verse_paragraph(["Line one", "Line two"]))   # spacing before jc
        self.assertSchemaOrdered(docxbuild.build_tafel_note(2, "T1, T2"))                    # spacing before jc

    def test_a_verse_with_a_footnote_keeps_its_reference(self):
        # GA 96, 17 December 1906: Goethe's verse ends in a footnote naming the poem.
        from rsarchive.models import RUN_BREAK
        runs = [Run(kind=RUN_TEXT, text="you are but a troubled guest"), Run(kind=RUN_BREAK),
                Run(kind=RUN_TEXT, text="in the darkness of this earth."),
                Run(kind=RUN_FOOTNOTE, footnote_ref=1)]
        xml = docxbuild.build_verse_paragraph([], runs, {1: 89})
        self.assertSchemaOrdered(xml)
        self.assertIn('<w:footnoteReference w:id="89"/>', xml)
        self.assertEqual(xml.count("<w:br/>"), 1)
        self.assertEqual(xml.count("<w:i/>"), 2)
        self.assertNotIn("Selige", xml)

    def test_a_drawing_kept_with_its_label(self):
        xml = illustrations.drawing_paragraph("rId9", 100, 100, 5, 6, "x.png", keep_next=True)
        self.assertSchemaOrdered(xml)                                 # keepNext before spacing
        self.assertIn("<w:keepNext/>", xml)
        self.assertNotIn("keepNext", illustrations.drawing_paragraph("rId9", 100, 100, 5, 6, "x"))
        self.assertTrue(illustrations.is_figure_label("Fig. 13"))
        self.assertTrue(illustrations.is_figure_label("Figure 2: the threefold man"))
        self.assertFalse(illustrations.is_figure_label("[ 30 ] The triangle (Fig. 13) is the symbol"))
        self.assertFalse(illustrations.is_figure_label("Figures of speech are not figures"))

    def test_table(self):
        rows = [["Adi-Buddha", "Adi-Atma", "Adi-Deva"],
                ["First Elemental Realm", "Deep Trance", "Divine Power"],
                ["Mineral Realm", "", "Power & Light"], ["Short row"]]
        xml = docxbuild.build_table(rows, has_header=True)
        self.assertSchemaOrdered(xml)
        self.assertEqual(xml.count("<w:tr>"), 4)
        self.assertEqual(xml.count("<w:tc>"), 12)              # the short row is padded
        self.assertEqual(xml.count("<w:tblHeader/>"), 1)
        self.assertIn("Power &amp; Light", xml)
        self.assertTrue(xml.endswith("</w:tbl><w:p><w:pPr><w:spacing w:after=\"0\"/></w:pPr></w:p>"))
        self.assertNotIn("<w:tblHeader/>", docxbuild.build_table(rows, has_header=False))

    def test_illustrations(self):
        self.assertSchemaOrdered(illustrations.drawing_paragraph("rId9", 100, 100, 5, 6, "Sketch"))
        self.assertSchemaOrdered(illustrations.note_paragraph(1, "T1"))


class RepackageTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.src = os.path.join(self.dir, "src.docx")
        docxpackage.write(self.src, PACKAGE)

    def test_untouched_parts_are_copied_byte_for_byte(self):
        out = os.path.join(self.dir, "out.docx")
        names = docxbuild.repackage(self.src, out, {
            "word/document.xml": DOC_HEAD + docxbuild.build_verse_paragraph(["one", "two"]) + DOC_TAIL})
        with zipfile.ZipFile(out) as z, zipfile.ZipFile(self.src) as zs:
            self.assertEqual(z.namelist(), names)
            self.assertEqual(z.read("word/styles.xml"), zs.read("word/styles.xml"))
            self.assertEqual(z.getinfo("word/styles.xml").date_time, zs.getinfo("word/styles.xml").date_time)

    def test_misordered_generated_xml_is_refused(self):
        out = os.path.join(self.dir, "bad.docx")
        bad = DOC_HEAD + '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="0"/></w:pPr></w:p>' + DOC_TAIL
        with self.assertRaises(docxpackage.DocxPackageError):
            docxbuild.repackage(self.src, out, {"word/document.xml": bad})
        self.assertFalse(os.path.exists(out))


class LeadingBreakTest(unittest.TestCase):
    """A book built without a contents page or cover must not open on a blank page."""

    BLANK = '<w:p w14:paraId="0B61D76E"><w:pPr><w:jc w:val="left"/></w:pPr></w:p>'
    CHAPTER = docxbuild.build_heading("First Lecture", page_break=True)
    OLD_CHAPTER = docxbuild.build_pagebreak() + docxbuild.build_heading("First Lecture")

    def test_a_heading_breaks_its_own_page(self):
        self.assertIn('<w:pStyle w:val="Heading1"/><w:pageBreakBefore/></w:pPr>', self.CHAPTER)
        self.assertNotIn('w:type="page"', self.CHAPTER)

    def test_an_older_break_paragraph_still_goes(self):
        doc = docxbuild.drop_leading_break(DOC_HEAD + self.BLANK + self.OLD_CHAPTER + DOC_TAIL)
        self.assertEqual(self.body(doc), docxbuild.build_heading("First Lecture"))

    def test_only_chapter_one_loses_its_break(self):
        second = docxbuild.build_heading("Second Lecture", page_break=True)
        doc = docxbuild.drop_leading_break(DOC_HEAD + self.BLANK + self.CHAPTER + second + DOC_TAIL)
        self.assertEqual(self.body(doc), docxbuild.build_heading("First Lecture") + second)

    def body(self, doc):
        return doc[doc.index("<w:body>") + len("<w:body>"):doc.index("<w:sectPr")]

    def test_the_template_blank_and_the_break_go(self):
        doc = docxbuild.drop_leading_break(DOC_HEAD + self.BLANK + self.CHAPTER + DOC_TAIL)
        self.assertEqual(self.body(doc), docxbuild.build_heading("First Lecture"))

    def test_a_break_after_real_content_stays(self):
        for before in ('<w:p><w:r><w:t>Cover text</w:t></w:r></w:p>',
                       '<w:p><w:bookmarkStart w:id="0" w:name="_GoBack"/></w:p>',
                       '<w:tbl><w:tr><w:tc><w:p/></w:tc></w:tr></w:tbl>'):
            doc = DOC_HEAD + before + self.CHAPTER + DOC_TAIL
            self.assertEqual(docxbuild.drop_leading_break(doc), doc, before)

    def test_a_contents_page_added_later_still_breaks_before_chapter_one(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "book.docx")
        doc = docxbuild.drop_leading_break(
            DOC_HEAD + self.BLANK + self.CHAPTER
            + '<w:p><w:r><w:t>[ 1 ] Text.</w:t></w:r></w:p>' + DOC_TAIL)
        docxpackage.write(path, dict(PACKAGE, **{"word/document.xml": doc.encode()}))
        self.assertEqual(illustrations.add_contents(path), 1)
        with zipfile.ZipFile(path) as z:
            body = z.read("word/document.xml").decode()
        paras = re.findall(r"<w:p\b.*?</w:p>", body, re.S)
        first = next(i for i, p in enumerate(paras) if "First Lecture" in p and "Heading1" in p)
        # The heading breaks the page itself: a break paragraph after a full contents
        # page would spill onto the next page and leave it blank.
        self.assertRegex(paras[first], r"<w:pageBreakBefore\s*/>")
        self.assertNotIn('w:type="page"', paras[first - 1])
        self.assertIn("Contents", paras[0])
        self.assertEqual(docxpackage.problems({"word/document.xml": body.encode()}), [])


class SharedTitleTest(unittest.TestCase):
    """GA 221 prints three lectures as "Moral Motivations…": all three must be built, and
    a second run over the result must add none of them again."""

    TEMPLATE = os.path.join(os.path.dirname(__file__), "..", "..", "templates", "print-template.docx")

    def lecture(self, day):
        from rsarchive.models import Block, Lecture, Positions
        return Lecture(ga="221", url="https://rsarchive.org/x/1923021%dp01.html" % day,
                       title="Moral Motivations", date_iso="1923-02-1%d" % day,
                       date_display="February 1%d, 1923" % day, city="Dornach",
                       positions=Positions(),
                       body=[Block.paragraph([Run.text_run("[ 1 ] Day %d." % day)]),
                             Block.paragraph([Run.text_run("[ 2 ] Later on day %d." % day)])])

    def headings(self, path):
        with zipfile.ZipFile(path) as z:
            doc = z.read("word/document.xml").decode()
        return re.findall(r'<w:pStyle w:val="Heading1"/>.*?<w:t[^>]*>([^<]*)</w:t>', doc)

    def test_lectures_sharing_a_title_are_all_built_once(self):
        d = tempfile.mkdtemp()
        first, again = os.path.join(d, "book.docx"), os.path.join(d, "again.docx")
        lectures = [self.lecture(6), self.lecture(7), self.lecture(8)]
        docxbuild.add_lectures(self.TEMPLATE, first, lectures + [self.lecture(7)])
        self.assertEqual(self.headings(first), ["Moral Motivations"] * 3)
        docxbuild.add_lectures(first, again, lectures)
        self.assertEqual(self.headings(again), ["Moral Motivations"] * 3)

    def test_a_sketch_goes_into_the_lecture_with_its_date(self):
        d = tempfile.mkdtemp()
        book, png = os.path.join(d, "book.docx"), os.path.join(d, "sketch.png")
        docxbuild.add_lectures(self.TEMPLATE, book, [self.lecture(6), self.lecture(7)])
        with zipfile.ZipFile(self.TEMPLATE) as z, open(png, "wb") as f:
            f.write(z.read("word/media/image1.png"))
        with self.assertRaises(LookupError):            # ambiguous without the date
            illustrations.embed_illustration(book, png, "Moral Motivations", "[ 2 ] Later")
        illustrations.embed_illustration(book, png, "Moral Motivations", "[ 2 ] Later",
                                         lecture_date="February 17, 1923")
        with zipfile.ZipFile(book) as z:
            paras = re.findall(r"<w:p\b.*?</w:p>", z.read("word/document.xml").decode(), re.S)
        day7 = next(i for i, p in enumerate(paras) if "Later on day 7." in p)
        day6 = next(i for i, p in enumerate(paras) if "Later on day 6." in p)
        self.assertIn("<w:drawing", paras[day7 - 1])
        self.assertNotIn("<w:drawing", paras[day6 - 1])


if __name__ == "__main__":
    unittest.main()
