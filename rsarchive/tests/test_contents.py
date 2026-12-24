"""Unit tests for the contents page: illustrations.add_contents, rsarchive.contents and
rsarchive.wordpdf.

Hermetic: a minimal .docx is assembled in a temp dir, PDF text is given as strings, and
Word is replaced by a fake runner. The properties worth protecting:
  * every entry links to a bookmark on its own heading, and the package stays clean;
  * a chapter's page is the first page after the previous chapter's that *starts*
    with its title, so "Apocalypse I" never lands on the "Apocalypse II" page;
  * page numbers are written into the entries and re-filling is a no-op;
  * Word only ever sees a uniquely named copy, and a failed render is an error.
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from rsarchive import contents, docxpackage, illustrations, wordpdf

try:
    import pymupdf
except ImportError:
    pymupdf = None

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
CT = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
      '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
      '<Default Extension="xml" ContentType="application/xml"/>'
      '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-'
      'officedocument.wordprocessingml.document.main+xml"/></Types>')
RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        'relationships/officeDocument" Target="word/document.xml"/></Relationships>')


def para(text, style=None):
    ppr = '<w:pPr><w:pStyle w:val="%s"/></w:pPr>' % style if style else ""
    return '<w:p>%s<w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % (ppr, text)


def chapter(title, date):
    return ('<w:p><w:r><w:br w:type="page"/></w:r></w:p>' + para(title, "Heading1")
            + para(date + " in Berlin", "Subtitle") + para("Body of %s." % title))


DOC = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
       '<w:document xmlns:w="%s" xmlns:r="http://schemas.openxmlformats.org/officeDocument/'
       '2006/relationships"><w:body>' % W
       + chapter("Apocalypse I", "October 3, 1904")
       + chapter("Apocalypse II", "October 10, 1904")
       + chapter("Pitris", "January 1, 1904")
       + '<w:sectPr><w:pgSz w:w="8400" w:h="11900"/><w:pgMar w:top="1080" w:right="720" '
         'w:bottom="806" w:left="1440"/></w:sectPr></w:body></w:document>')


class ContentsTestBase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = temp.name
        self.docx = os.path.join(self.dir, "book.docx")
        with zipfile.ZipFile(self.docx, "w") as z:
            z.writestr("[Content_Types].xml", CT)
            z.writestr("_rels/.rels", RELS)
            z.writestr("word/document.xml", DOC)

    def doc(self):
        with zipfile.ZipFile(self.docx) as z:
            return z.read("word/document.xml").decode()


class AddContentsTest(ContentsTestBase):
    def test_entries_link_to_bookmarked_headings(self):
        self.assertEqual(illustrations.add_contents(self.docx), 3)
        doc = self.doc()
        self.assertEqual(contents.entries(doc), [("_contents_001", "Apocalypse I"),
                                                 ("_contents_002", "Apocalypse II"),
                                                 ("_contents_003", "Pitris")])
        self.assertIn("Apocalypse I — October 3, 1904", doc)
        self.assertIn('w:leader="dot" w:pos="6240"', doc)        # right margin: 8400-1440-720
        self.assertEqual(docxpackage.problems({"word/document.xml": doc.encode()}), [])

    def test_bookmark_ids_are_unique_and_balanced(self):
        illustrations.add_contents(self.docx)
        doc = self.doc()
        starts = re.findall(r'<w:bookmarkStart w:id="(\d+)"', doc)
        ends = re.findall(r'<w:bookmarkEnd w:id="(\d+)"', doc)
        self.assertEqual(len(set(starts)), 3)
        self.assertEqual(sorted(starts), sorted(ends))

    def test_page_break_before_takes_its_schema_place_once(self):
        ppr = ('<w:pPr><w:pStyle w:val="Heading1"/><w:pageBreakBefore w:val="0"/>'
               '<w:keepNext/><w:jc w:val="center"/></w:pPr>')
        root = ('<w:document xmlns:w="%s" xmlns:w14="http://schemas.microsoft.com/'
                'office/word/2010/wordml"><w:body/></w:document>' % docxpackage.W)
        self.assertEqual(illustrations._page_break_before(ppr, root),
                         '<w:pPr><w:pStyle w:val="Heading1" /><w:keepNext />'
                         '<w:pageBreakBefore /><w:jc w:val="center" /></w:pPr>')

    def test_a_second_run_changes_nothing(self):
        illustrations.add_contents(self.docx)
        before = self.doc()
        self.assertEqual(illustrations.add_contents(self.docx), 0)
        self.assertEqual(self.doc(), before)


class FindPagesTest(unittest.TestCase):
    HEADINGS = [("a", "Apocalypse I"), ("b", "Apocalypse II"), ("c", "Pitris")]

    def test_prefix_titles_and_body_lines_do_not_mislead(self):
        texts = ["Contents Apocalypse I — October 3 Apocalypse II — October 10",
                 "Apocalypse II is mentioned first in a body line",     # not chapter I
                 "Apocalypse I The 1st of 3 lectures",
                 "Pitris are discussed here, before their chapter",     # not "Pitris "+…
                 "Apocalypse II The 2nd of 3 lectures",
                 "Pitris The 3rd of 3 lectures"]
        # "Pitris are…" does start with "Pitris ", but it precedes chapter II, and the
        # search for each chapter starts after the previous chapter's page.
        self.assertEqual(contents.find_pages(texts, self.HEADINGS), {"a": 3, "b": 5, "c": 6})

    def test_a_missing_chapter_is_named(self):
        with self.assertRaises(LookupError) as err:
            contents.find_pages(["Apocalypse I x", "Apocalypse II x"], self.HEADINGS)
        self.assertIn("Pitris", str(err.exception))


class FillPagesTest(ContentsTestBase):
    def setUp(self):
        super().setUp()
        illustrations.add_contents(self.docx)

    def test_numbers_are_written_and_refilling_is_a_no_op(self):
        doc, changed = contents.set_pages(self.doc(), {"_contents_001": 7, "_contents_003": 30})
        self.assertEqual(changed, 2)
        self.assertRegex(doc, r'_contents_001".*?<w:tab/>.*?<w:t[^>]*>7</w:t>')
        self.assertEqual(contents.set_pages(doc, {"_contents_001": 7})[1], 0)

    def test_renders_until_two_agree(self):
        renders = iter([["Contents", "Apocalypse I x", "Apocalypse II x", "Pitris x"],
                        ["Contents", "More contents", "Apocalypse I x", "Apocalypse II x",
                         "Pitris x"],
                        ["Contents", "More contents", "Apocalypse I x", "Apocalypse II x",
                         "Pitris x"]])
        with mock.patch.object(contents, "page_texts", lambda pdf: next(renders)):
            pages = contents.fill_pages(self.docx, render=lambda d: "x.pdf", log=lambda m: None)
        self.assertEqual(pages, {"_contents_001": 3, "_contents_002": 4, "_contents_003": 5})
        self.assertRegex(self.doc(), r'_contents_003".*?<w:t[^>]*>5</w:t>')


@unittest.skipIf(pymupdf is None, "edition extra is unavailable")
class LinkedPagesTest(ContentsTestBase):
    PAGES = {"_contents_001": 2, "_contents_002": 2, "_contents_003": 3}

    def setUp(self):
        super().setUp()
        doc = self.doc().replace('w:val="Subtitle"', 'w:val="Normal"')
        illustrations._repackage_byte_for_byte(
            self.docx, self.docx, changed={"word/document.xml": doc.encode()})
        illustrations.add_contents(self.docx, page_slots=False)

    def proof(self, name, numbers=(), *, mislinked=False):
        path = os.path.join(self.dir, name + ".pdf")
        with pymupdf.open() as pdf:
            for _ in range(3):
                pdf.new_page()
            toc = pdf[0]
            toc.insert_text((70, 60), "Contents")
            for i, (label, page, target_y) in enumerate([
                ("Apocalypse I", 1, 100),
                ("Apocalypse II", 1, 380),
                ("Pitris", 2, 130),
            ]):
                row_y = 100 + 30 * i
                toc.insert_text((70, row_y), label)
                pdf[page].insert_text((70, target_y), label)
                toc.insert_link({"kind": pymupdf.LINK_GOTO, "page": page,
                                 "from": toc.search_for(label)[-1],
                                 "to": pymupdf.Point(70, 490 if mislinked else target_y - 10)})
                if numbers:
                    toc.insert_text((450, row_y), f".......{numbers[i]}")
            pdf.save(path)
        return path

    def test_resolves_shared_pages_and_rechecks_the_printed_numbers(self):
        initial = self.proof("initial")
        final = self.proof("final", [2, 2, 3])
        render = mock.Mock(side_effect=[initial, final])
        pages = contents.fill_pages(self.docx, linked=True, render=render, log=lambda _: None)
        self.assertEqual(pages, self.PAGES)
        self.assertEqual(render.call_count, 2)
        self.assertEqual(self.doc().count('w:leader="dot"'), 3)
        self.assertRegex(self.doc(), r'_contents_002".*?<w:tab/>.*?<w:t[^>]*>2</w:t>')
        self.assertEqual(docxpackage.problems({"word/document.xml": self.doc().encode()}), [])

    def test_check_is_read_only_and_rejects_a_wrong_printed_number(self):
        contents.fill_pages(self.docx, linked=True, pdf=self.proof("initial"))
        valid = self.proof("valid", [2, 2, 3])
        wrong = self.proof("wrong", [2, 3, 3])
        with open(self.docx, "rb") as stream:
            before = stream.read()
        self.assertEqual(contents.fill_pages(self.docx, linked=True, check=True, pdf=valid),
                         self.PAGES)
        with self.assertRaisesRegex(ValueError, "printed contents numbers"):
            contents.fill_pages(self.docx, linked=True, check=True, pdf=wrong)
        with open(self.docx, "rb") as stream:
            self.assertEqual(before, stream.read())

    def test_rejects_a_link_to_the_right_page_at_the_wrong_position(self):
        proof = self.proof("mislinked", mislinked=True)
        with self.assertRaisesRegex(LookupError, "does not land at 'Apocalypse I'"):
            contents.fill_pages(self.docx, linked=True, pdf=proof)


class _Result:
    def __init__(self, returncode=0, stderr=""):
        self.returncode, self.stderr, self.stdout = returncode, stderr, ""


class WordPdfTest(ContentsTestBase):
    def setUp(self):
        super().setUp()
        self.dir = os.path.realpath(self.dir)
        self.calls = []

    def fake_word(self, ok=True):
        def run(argv, **kw):
            self.calls.append((argv, kw))
            if ok:
                with open(argv[3], "wb") as fh:               # Word saved the PDF
                    fh.write(b"%PDF")
            return _Result(0 if ok else 1, "" if ok else "Word did not open")
        return run

    def test_word_reuses_the_folder_with_distinct_proof_names(self):
        with mock.patch.object(wordpdf, "_check_word", lambda: None):
            pdf = wordpdf.word_pdf(self.docx, work_dir=self.dir, runner=self.fake_word())
            second = wordpdf.word_pdf(self.docx, work_dir=self.dir, runner=self.fake_word())
        for argv, _ in self.calls:
            self.assertEqual(argv[:2], ["osascript", "-"])
            copy, rendered, name = argv[2:5]
            self.assertRegex(name, r"^proof-.+\.docx$")
            self.assertEqual(os.path.basename(copy), name)
            self.assertEqual(os.path.dirname(copy), os.path.join(self.dir, "WordExchange"))
            self.assertEqual(os.path.splitext(copy)[0] + ".pdf", rendered)
        self.assertNotEqual(self.calls[0][0][2], self.calls[1][0][2])
        self.assertNotEqual(pdf, second)
        self.assertEqual(os.listdir(os.path.join(self.dir, "WordExchange")), [])
        self.assertNotIn("active document", wordpdf._SCRIPT)
        self.assertNotIn("current date", wordpdf._SCRIPT)
        self.assertNotIn("do shell script", wordpdf._SCRIPT)
        self.assertTrue(str(pdf).endswith("book.pdf") and os.path.exists(pdf))

    def test_word_uses_heading_bookmarks_for_body_links_in_the_proof_copy(self):
        doc = DOC
        for number, title in enumerate(("Apocalypse I", "Apocalypse II"), 1):
            heading = para(title, "Heading1")
            doc = doc.replace(heading, f'<w:bookmarkStart w:id="{number}" w:name="chapter_{number}"/>'
                              + heading)
            body = para(f"Body of {title}.")
            link = (f'<w:hyperlink w:anchor="chapter_{3 - number}">'
                    '<w:r><w:t>See chapter</w:t></w:r></w:hyperlink>')
            doc = doc.replace(body, body + f'<w:p>{link}</w:p><w:bookmarkEnd w:id="{number}"/>')
        doc = doc.replace("<w:sectPr>",
                          '<w:p><w:bookmarkStart w:id="3" w:name="note"/>'
                          '<w:r><w:t>Note</w:t></w:r><w:bookmarkEnd w:id="3"/></w:p>'
                          '<w:p><w:hyperlink w:anchor="note"><w:r><w:t>See note</w:t></w:r>'
                          '</w:hyperlink></w:p><w:sectPr>')
        docxpackage.repackage(self.docx, self.docx, {"word/document.xml": doc})
        illustrations.add_contents(self.docx)
        source = Path(self.docx).read_bytes()

        def inspect_and_render(argv, **kwargs):
            copied = docxpackage.read(argv[2])[2]
            original = docxpackage.read(self.docx)[2]
            self.assertEqual([part for part in original if original[part] != copied[part]],
                             ["word/document.xml"])
            xml = copied["word/document.xml"].decode()
            self.assertEqual(re.findall(r'w:anchor="([^"]+)"', xml),
                             ["_contents_001", "_contents_002", "_contents_003",
                              "_contents_002", "_contents_001", "note"])
            self.assertEqual(re.findall(r'<w:bookmarkStart[^>]* w:name="([^"]+)"', xml),
                             re.findall(r'<w:bookmarkStart[^>]* w:name="([^"]+)"', self.doc()))
            return self.fake_word()(argv, **kwargs)

        with mock.patch.object(wordpdf, "_check_word"):
            wordpdf.word_pdf(self.docx, work_dir=self.dir, runner=inspect_and_render)
        self.assertEqual(Path(self.docx).read_bytes(), source)

    def test_out_moves_the_pdf(self):
        out = os.path.join(self.dir, "out", "final.pdf")
        with mock.patch.object(wordpdf, "_check_word", lambda: None):
            pdf = wordpdf.word_pdf(self.docx, out=out, work_dir=self.dir, runner=self.fake_word())
        self.assertEqual(str(pdf), os.path.realpath(out))
        self.assertTrue(os.path.exists(out))

    def test_a_failed_render_is_an_error(self):
        with mock.patch.object(wordpdf, "_check_word", lambda: None), \
                self.assertRaises(RuntimeError) as err:
            wordpdf.word_pdf(self.docx, work_dir=self.dir, runner=self.fake_word(ok=False))
        self.assertIn("Word did not open", str(err.exception))
        self.assertEqual(os.listdir(os.path.join(self.dir, "WordExchange")), [])

    def test_a_timed_out_render_cleans_up_and_names_the_permission_folder(self):
        runner = mock.Mock(side_effect=subprocess.TimeoutExpired("osascript", 1))
        with mock.patch.object(wordpdf, "_check_word"), \
                self.assertRaisesRegex(RuntimeError, "grant access to .*WordExchange"):
            wordpdf.word_pdf(self.docx, work_dir=self.dir, runner=runner)
        self.assertEqual(os.listdir(os.path.join(self.dir, "WordExchange")), [])


if __name__ == "__main__":
    unittest.main()
