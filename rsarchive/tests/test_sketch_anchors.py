"""Unit tests for anchoring inline sketches: images.body_sketches + embed_illustration.

Hermetic: a minimal .docx is assembled in a temp dir. The property worth protecting is
that a sketch closing its lecture (no paragraph after it, as at the end of GA 90a's
"Description of the Rounds") is still embedded, after the lecture's last paragraph and
before the next lecture, and that re-running adds nothing.
"""
from __future__ import annotations

import os
import re
import tempfile
import types
import unittest
import zipfile

from rsarchive import illustrations, images
from rsarchive.models import Block, Run

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4"
    "890000000a49444154789c6360000002000100ffff03000006000557bfabd400"
    "00000049454e44ae426082")

CT = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
      '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
      '<Default Extension="xml" ContentType="application/xml"/>'
      '<Default Extension="png" ContentType="image/png"/>'
      '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-'
      'officedocument.wordprocessingml.document.main+xml"/>'
      '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-'
      'officedocument.wordprocessingml.styles+xml"/></Types>')
PKG_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/officeDocument" Target="word/document.xml"/></Relationships>')
DOC_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/styles" Target="styles.xml"/></Relationships>')


def para(text, style=None):
    ppr = '<w:pPr><w:pStyle w:val="%s"/></w:pPr>' % style if style else ""
    return '<w:p>%s<w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % (ppr, text)


DOC = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
       '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
       ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
       ' xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
       "<w:body>"
       + para("Description of the Rounds", "Heading1")
       + para("[ 15 ] It passes through the second race there.")
       + para("[ 16 ] Here is how the process works:")
       + para("Microcosm and Macrocosm", "Heading1")
       + para("[ 1 ] Next lecture.")
       + "</w:body></w:document>")


def body_text(doc):
    return [re.sub(r"<[^>]+>", "", p) or ("[img]" if "<w:drawing" in p else "")
            for p in re.findall(r"<w:p\b.*?</w:p>", doc, re.S)]


class BodySketchesTest(unittest.TestCase):
    def test_a_closing_sketch_anchors_after_the_last_paragraph(self):
        lecture = types.SimpleNamespace(body=[
            Block.paragraph([Run.text_run("[ 9 ] The first state of the second round.")]),
            Block.image("/x/images/90-04.webp"),
            Block.paragraph([Run.text_run("[ 10 ] It is once again in a state.")]),
            Block.paragraph([Run.text_run("[ 16 ] Here is how the process works:")]),
            Block.image("/x/images/90-05.webp"),
        ])
        found = images.body_sketches(lecture)
        self.assertEqual([(s.filename, s.before_prefix, s.after_prefix) for s in found], [
            ("90-04.webp", "[ 10 ] It is once again in a state.", ""),
            ("90-05.webp", "", "[ 16 ] Here is how the process works:"),
        ])

    def test_a_relative_src_resolves_against_the_lecture_page(self):
        # GA-183's Ninth Lecture links "images/183-01.webp", which lives beside the page,
        # not at the site root; an absolute src is unaffected by the page it is on.
        page = "https://rsarchive.org/Lectures/GA183/English/SOL/19180902p01.html"
        lecture = types.SimpleNamespace(url=page, body=[
            Block.image("images/183-01.webp"),
            Block.image("/Lectures/GA183/images/183-02.webp"),
            Block.paragraph([Run.text_run("[ 10 ] For example.")]),
        ])
        self.assertEqual([s.url for s in images.body_sketches(lecture)], [
            "https://rsarchive.org/Lectures/GA183/English/SOL/images/183-01.webp",
            "https://rsarchive.org/Lectures/GA183/images/183-02.webp",
        ])


class EmbedAfterTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.docx = os.path.join(self.dir, "book.docx")
        with zipfile.ZipFile(self.docx, "w") as z:
            z.writestr("[Content_Types].xml", CT)
            z.writestr("_rels/.rels", PKG_RELS)
            z.writestr("word/document.xml", DOC)
            z.writestr("word/_rels/document.xml.rels", DOC_RELS)
            z.writestr("word/styles.xml", "<styles/>")
        self.png = os.path.join(self.dir, "90-05.png")
        open(self.png, "wb").write(PNG)

    def embed(self):
        illustrations.embed_illustration(self.docx, self.png, "Description of the Rounds",
                                         before_prefix="",
                                         after_prefix="[ 16 ] Here is how the process")

    def read(self):
        with zipfile.ZipFile(self.docx) as z:
            return z.read("word/document.xml").decode()

    def test_the_sketch_follows_the_paragraph_and_precedes_the_next_lecture(self):
        self.embed()
        self.assertEqual(body_text(self.read()), [
            "Description of the Rounds",
            "[ 15 ] It passes through the second race there.",
            "[ 16 ] Here is how the process works:",
            "[img]",
            "Microcosm and Macrocosm",
            "[ 1 ] Next lecture.",
        ])

    def test_rerunning_adds_nothing(self):
        self.embed()
        self.embed()
        self.assertEqual(self.read().count("<w:drawing"), 1)

    def test_no_anchor_at_all_is_refused(self):
        with self.assertRaises(ValueError):
            illustrations.embed_illustration(self.docx, self.png, "Description of the Rounds",
                                             before_prefix="")


if __name__ == "__main__":
    unittest.main()


def png_of(width, height):
    """A PNG header of the given size: ``png_dims`` reads only the IHDR chunk."""
    return (b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR"
            + width.to_bytes(4, "big") + height.to_bytes(4, "big") + b"\x08\x06\x00\x00\x00")


class SharedAnchorTest(unittest.TestCase):
    """Two sketches with no text between them anchor to one paragraph (GA 295's Third
    Seminar Discussion): both are embedded, in order, and a re-run adds neither again."""

    def test_both_are_embedded_in_order_and_only_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            docx = os.path.join(tmp, "in.docx")
            with zipfile.ZipFile(docx, "w") as z:
                z.writestr("[Content_Types].xml", CT)
                z.writestr("_rels/.rels", PKG_RELS)
                z.writestr("word/_rels/document.xml.rels", DOC_RELS)
                z.writestr("word/document.xml", DOC)
                z.writestr("word/styles.xml", '<?xml version="1.0"?><w:styles xmlns:w='
                           '"http://schemas.openxmlformats.org/wordprocessingml/2006/main"/>')
            pngs = [os.path.join(tmp, n) for n in ("06.png", "06a.png")]
            for path in pngs:
                with open(path, "wb") as f:
                    f.write(PNG)
            for _ in range(2):
                for path in pngs:
                    illustrations.embed_illustration(docx, path, "Description of the Rounds",
                                                     "[ 16 ] Here is how")
            with zipfile.ZipFile(docx) as z:
                doc = z.read("word/document.xml").decode()
            self.assertEqual(re.findall(r'<wp:docPr id="\d+" name="([^"]+)"', doc),
                             ["06.png", "06a.png"])


class SketchWidthTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def png(self, width, height):
        path = os.path.join(self.dir, f"{width}x{height}.png")
        open(path, "wb").write(png_of(width, height))
        return path

    def test_a_small_sketch_keeps_its_web_size(self):
        # GA 96's square among the Christmas signs is 57 px wide: 1.5 cm, not 10 cm.
        self.assertEqual(illustrations.sketch_width_emu(self.png(57, 65)), 57 * 9525)

    def test_a_large_sketch_is_capped_at_the_default_width(self):
        self.assertEqual(illustrations.sketch_width_emu(self.png(400, 370)),
                         illustrations.DEFAULT_WIDTH_EMU)

    def test_an_unreadable_image_gets_the_default_width(self):
        path = os.path.join(self.dir, "x.png")
        open(path, "wb").write(b"not a png")
        self.assertEqual(illustrations.sketch_width_emu(path), illustrations.DEFAULT_WIDTH_EMU)

    def test_lecture_sketches_are_embedded_at_their_web_size(self):
        docx = os.path.join(self.dir, "book.docx")
        with zipfile.ZipFile(docx, "w") as z:
            z.writestr("[Content_Types].xml", CT)
            z.writestr("_rels/.rels", PKG_RELS)
            z.writestr("word/document.xml", DOC)
            z.writestr("word/_rels/document.xml.rels", DOC_RELS)
            z.writestr("word/styles.xml", "<styles/>")
        sketch = types.SimpleNamespace(num=1, local_path=self.png(57, 65), width_emu=0,
                                       before_prefix="[ 16 ] Here is", after_prefix="")
        lecture = types.SimpleNamespace(title="Description of the Rounds", date_display="",
                                        images=types.SimpleNamespace(sketches=[sketch]))
        illustrations.embed_lecture_sketches(docx, lecture)
        with zipfile.ZipFile(docx) as z:
            doc = z.read("word/document.xml").decode()
        self.assertIn(f'<wp:extent cx="{57 * 9525}" cy="{round(57 * 9525 * 65 / 57)}"/>', doc)
