"""The audit must distinguish clickable text from links that merely share a page."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rsarchive import pdf_links

try:
    import pymupdf
except ImportError:
    pymupdf = None


@unittest.skipIf(pymupdf is None, "edition extra is unavailable")
class PdfLinksTest(unittest.TestCase):
    def test_real_annotations_for_split_labels_and_return_links(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "proof.pdf"
            with pymupdf.open() as pdf:
                pdf.new_page()
                pdf.new_page()
                first, second = pdf[0], pdf[1]
                first.insert_text((50, 70), "See the")
                first.insert_text((50, 84), "chapter")
                first.insert_text((50, 105), "Unlinked")
                first.insert_text((50, 140), "Wrong spot")
                first.insert_text((50, 180), "Partial link")
                second.insert_text((50, 180), "Chapter title")
                second.insert_text((50, 220), "Return to contents")

                def link(page, label, target, y):
                    page.insert_link({"kind": pymupdf.LINK_GOTO, "page": target,
                                      "from": page.search_for(label)[0],
                                      "to": pymupdf.Point(50, y)})

                link(first, "See the", 1, 170)
                link(first, "chapter", 1, 170)
                link(first, "Wrong spot", 1, 210)
                link(first, "Partial", 1, 170)
                link(second, "Return to contents", 0, 60)
                pdf.save(path)

            loc, expected = pdf_links.Location, pdf_links.ExpectedLink
            title, entry = loc(2, "Chapter title"), loc(1, "See the chapter")
            report = pdf_links.audit(path, [
                expected(entry, title),
                expected(loc(2, "Return to contents"), entry),
                expected(loc(1, "Unlinked"), title),
                expected(loc(1, "Wrong spot"), title),
                expected(loc(1, "Partial link"), title),
                expected(entry, loc(1, "Wrong spot")),
            ])
            self.assertEqual((report["checked"], report["failed"]), (6, 4))
            self.assertIn("no clickable annotation", report["links"][2]["error"])
            self.assertIn("away from the expected target", report["links"][3]["error"])
            self.assertIn("no clickable annotation", report["links"][4]["error"])
            self.assertIn("expected internal link to p. 1, got p. 2", report["links"][5]["error"])


class ExpectationsTest(unittest.TestCase):
    def test_occurrence_and_ambiguity(self):
        glyphs = ("NoteNote", list(range(8)))
        with self.assertRaisesRegex(ValueError, "2 matches"):
            pdf_links._locate(glyphs, pdf_links.Location(3, "Note"))
        self.assertEqual(pdf_links._locate(glyphs, pdf_links.Location(3, "Note", 2)),
                         [4, 5, 6, 7])

    def test_rejects_an_empty_manifest_and_malformed_locations(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "expected.json"
            path.write_text("[]")
            with self.assertRaisesRegex(ValueError, "nonempty"):
                pdf_links.load_expectations(path)
            source = {"page": 1, "text": "Contents"}
            target = {"page": True, "text": "Chapter"}
            path.write_text(json.dumps([{"source": source, "target": target}]))
            with self.assertRaisesRegex(ValueError, "link 1: page must"):
                pdf_links.load_expectations(path)
