"""Unit tests for rsarchive.images — the Steiner e.Lib fallback.

Hermetic: ``urllib.request.urlopen`` is stubbed, so nothing is fetched. The property
under test is that a file rsarchive no longer serves is still recovered, because the
mirror publishes the illustration tree at the SAME paths under its own host.
"""
from __future__ import annotations

import os
import tempfile
import types
import unittest
import urllib.error
import urllib.request

from rsarchive import images
from rsarchive.models import IMAGE_SKETCH, IMAGE_TAFEL, Image, Images

RSARCHIVE = "https://rsarchive.org/Lectures/GA110/English/APC1928/images/pag61m.gif"
GIF = b"GIF89a-pretend-bytes"


class _Response:
    def __init__(self, data):
        self._data = data

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeNet:
    """Serves only the urls it was given; everything else 404s."""

    def __init__(self, available: dict):
        self.available = available
        self.tried: list = []

    def __call__(self, req, timeout=None):
        url = req.get_full_url()
        self.tried.append(url)
        if url in self.available:
            return _Response(self.available[url])
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)


class MirrorUrlTest(unittest.TestCase):
    def test_the_path_is_preserved_on_the_mirror(self):
        self.assertEqual(images.mirror_url(RSARCHIVE),
                         images.MIRROR_BASE
                         + "/Lectures/GA110/English/APC1928/images/pag61m.gif")

    def test_a_mirror_url_is_not_rewritten_again(self):
        self.assertEqual(images.mirror_url(images.mirror_url(RSARCHIVE)), "")

    def test_a_urlless_image_yields_nothing(self):
        self.assertEqual(images.mirror_url(""), "")


class DownloadFallbackTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.dest = os.path.join(self.dir, "pag61m.gif")
        self._real = urllib.request.urlopen
        self.addCleanup(setattr, urllib.request, "urlopen", self._real)

    def install(self, available):
        net = FakeNet(available)
        urllib.request.urlopen = net
        return net

    def test_rsarchive_is_preferred_when_it_serves_the_file(self):
        net = self.install({RSARCHIVE: GIF})
        got = images._download_one(RSARCHIVE, self.dest, False, 5)
        self.assertEqual(got, self.dest)
        self.assertEqual(open(self.dest, "rb").read(), GIF)
        self.assertEqual(net.tried, [RSARCHIVE])      # the mirror is never consulted

    def test_a_dead_rsarchive_file_is_recovered_from_the_mirror(self):
        net = self.install({images.mirror_url(RSARCHIVE): GIF})
        seen = []
        got = images._download_one(RSARCHIVE, self.dest, False, 5, log=seen.append)
        self.assertEqual(got, self.dest)
        self.assertEqual(open(self.dest, "rb").read(), GIF)
        self.assertEqual(net.tried, [RSARCHIVE, images.mirror_url(RSARCHIVE)])
        self.assertTrue(any("mirror" in m for m in seen))

    def test_dead_on_both_hosts_gives_up_without_writing(self):
        self.install({})
        self.assertIsNone(images._download_one(RSARCHIVE, self.dest, False, 5))
        self.assertFalse(os.path.exists(self.dest))

    def test_an_existing_file_is_not_refetched(self):
        open(self.dest, "wb").write(b"already here")
        net = self.install({RSARCHIVE: GIF})
        self.assertEqual(images._download_one(RSARCHIVE, self.dest, False, 5), self.dest)
        self.assertEqual(net.tried, [])


class SameNameDifferentFolderTest(unittest.TestCase):
    """GA-183 links two different drawings named 183-01.webp: one in the GA's own
    images/ (Second Lecture), one under English/SOL/images/ (Ninth Lecture)."""

    GA_LEVEL = "https://rsarchive.org/Lectures/GA183/images/183-01.webp"
    SOL = "https://rsarchive.org/Lectures/GA183/English/SOL/images/183-01.webp"
    TAFEL = "https://rsarchive.org/Lectures/GA183/German/images/183-T01.webp"

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._real = urllib.request.urlopen
        self.addCleanup(setattr, urllib.request, "urlopen", self._real)
        urllib.request.urlopen = FakeNet({self.GA_LEVEL: b"second", self.SOL: b"ninth",
                                          self.TAFEL: b"tafel"})

    def download(self, *imgs):
        got = images.download_images("183", self.dir, Images(
            sketches=[i for i in imgs if i.kind == IMAGE_SKETCH],
            tafeln=[i for i in imgs if i.kind == IMAGE_TAFEL]))
        return [open(i.local_path, "rb").read() for i in got.sketches + got.tafeln]

    def sketch(self, url):
        return Image(kind=IMAGE_SKETCH, num=1, url=url, filename="183-01.webp")

    def test_each_drawing_keeps_its_own_file(self):
        self.assertEqual(self.download(self.sketch(self.GA_LEVEL), self.sketch(self.SOL)),
                         [b"second", b"ninth"])

    def test_the_ga_level_sketch_and_tafeln_keep_their_flat_paths(self):
        tafel = Image(kind=IMAGE_TAFEL, num=1, url=self.TAFEL, filename="183-T01.webp")
        first = self.sketch(self.GA_LEVEL)
        self.download(first, tafel)
        self.assertEqual(first.local_path, os.path.join(self.dir, "GA183", "183-01.webp"))
        self.assertEqual(tafel.local_path, os.path.join(self.dir, "GA183", "183-T01.webp"))


class EditionLinkFallbackTest(unittest.TestCase):
    """GA 161's Second Lecture (SOL) links images/161-04.webp beside the page, which
    404s; the file is served from the volume's own images/ folder."""

    DEAD = "https://rsarchive.org/Lectures/GA161/English/SOL/images/161-04.webp"
    LIVE = "https://rsarchive.org/Lectures/GA161/images/161-04.webp"

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._real = urllib.request.urlopen
        self.addCleanup(setattr, urllib.request, "urlopen", self._real)

    def test_the_volume_url_drops_the_edition_folder(self):
        self.assertEqual(images.volume_url(self.DEAD), self.LIVE)
        self.assertEqual(images.volume_url(self.LIVE), "")

    def test_a_dead_edition_link_is_taken_from_the_volume_folder(self):
        urllib.request.urlopen = FakeNet({self.LIVE: b"figure 4"})
        seen = []
        sk = Image(kind=IMAGE_SKETCH, num=4, url=self.DEAD, filename="161-04.webp")
        images.download_images("161", self.dir, Images(sketches=[sk]), log=seen.append)
        self.assertEqual(open(sk.local_path, "rb").read(), b"figure 4")
        self.assertTrue(any("dead link" in m for m in seen))

    def test_the_edition_copy_wins_when_it_exists(self):
        urllib.request.urlopen = FakeNet({self.DEAD: b"edition", self.LIVE: b"volume"})
        sk = Image(kind=IMAGE_SKETCH, num=4, url=self.DEAD, filename="161-04.webp")
        images.download_images("161", self.dir, Images(sketches=[sk]))
        self.assertEqual(open(sk.local_path, "rb").read(), b"edition")


class ConvertedNameTest(unittest.TestCase):
    """GA 161 serves two drawings as 161-03.webp (First Lecture) and 161-03.png
    (Thirteenth Lecture); the converted webp must not take the png's name."""

    def test_the_converted_png_keeps_the_source_extension(self):
        import subprocess
        d = tempfile.mkdtemp()
        webp, real_png = os.path.join(d, "161-03.webp"), os.path.join(d, "161-03.png")
        open(webp, "wb").write(b"w"); open(real_png, "wb").write(b"thirteenth")
        calls = []
        real_run = subprocess.run
        def fake_run(cmd, **kw):
            calls.append(cmd); open(cmd[-1], "wb").write(b"converted")
        subprocess.run = fake_run
        self.addCleanup(setattr, subprocess, "run", real_run)
        sk = Image(kind=IMAGE_SKETCH, num=3, url="u", filename="161-03.webp", local_path=webp)
        images.convert_sketches_png(Images(sketches=[sk]))
        self.assertEqual(sk.local_path, webp + ".png")
        self.assertEqual(open(real_png, "rb").read(), b"thirteenth")


class SolTafelNamesTest(unittest.TestCase):
    """GA 221's SOL pages place blackboard drawings named images/Tafel_N.webp in the
    English text. They are Tafeln, not sketches: listed for the ⟦TEMP-TAFEL⟧ note,
    saved as {ga}-T{NN}, and never embedded."""

    PAGE = ('<html><body><div class="contentBegins"><h3>5. Knowledge of the Earth</h3>'
            '<p><span class="paragraphMarker">[ 23 ] </span>A paragraph before the board.</p>'
            '<p><img src="images/Tafel_1.webp" alt="Blackboard Drawing"></p>'
            '<p><span class="paragraphMarker">[ 24 ] </span>One need only keep this in mind.</p>'
            '<p><img src="images/221-02.webp" alt="Sketch"></p>'
            '<p><span class="paragraphMarker">[ 25 ] </span>After the sketch, long enough.</p>'
            "</div></body></html>")
    URL = "https://rsarchive.org/Lectures/GA221/English/SOL/19230210p01.html"

    def test_discovered_as_a_tafel_with_the_volume_name(self):
        found = images.discover_images(types.SimpleNamespace(ga="221", url=self.URL), self.PAGE)
        self.assertEqual([(t.num, t.filename, t.url) for t in found.tafeln], [
            (1, "221-T01.webp", "https://rsarchive.org/Lectures/GA221/English/SOL/images/Tafel_1.webp")])
        self.assertEqual([s.filename for s in found.sketches], ["221-02.webp"])

    def test_the_body_keeps_it_as_a_tafel_so_it_is_not_embedded(self):
        from rsarchive.parse import extract_body
        blocks, _ = extract_body(self.PAGE)
        lecture = types.SimpleNamespace(url=self.URL, body=blocks)
        self.assertEqual([b.img_kind for b in blocks if b.type == "image"], [IMAGE_TAFEL, IMAGE_SKETCH])
        self.assertEqual([s.filename for s in images.body_sketches(lecture)], ["221-02.webp"])


class TafelMetadataTest(unittest.TestCase):
    """``rsarchive images`` writes GA{ga}/metadata.json in the old get-lecture-images
    format, one lecture row per edition that shows a board, and merges into an existing
    file without losing the fields added to it by hand."""

    @staticmethod
    def row(title, book, date="1921-09-23", city="Dornach"):
        return types.SimpleNamespace(title=title, book_title=book, date_iso=date, city=city)

    @staticmethod
    def tafel(num, local_path=None):
        return Image(kind=IMAGE_TAFEL, num=num, filename=f"207-T{num:02d}.webp",
                     url=f"https://rsarchive.org/Lectures/GA207/English/AP1985/images/207-T{num:02d}.webp",
                     local_path=local_path)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "GA207", "metadata.json")

    def read(self):
        import json
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def test_a_board_lists_every_edition_that_shows_it(self):
        boards: dict = {}
        images.record_tafeln(boards, "207", self.row("Lecture I", "Cosmosophy Vol. I (GA-207)"),
                             [self.tafel(2), self.tafel(1, "out/GA207/207-T01.webp")])
        images.record_tafeln(boards, "207", self.row("Evil and the Power of Thought", "Single Translation"),
                             [self.tafel(1)])
        images.record_tafeln(boards, "207", self.row("Evil and the Power of Thought", "Single Translation"),
                             [self.tafel(1)])                       # same row again: listed once
        self.assertEqual(images.write_tafel_metadata("207", self.tmp.name, boards), self.path)
        data = self.read()
        self.assertEqual([b["tafel_number"] for b in data], [1, 2])
        self.assertEqual(data[0], {
            "tafel_number": 1, "ga": 207, "local_path": "out/GA207/207-T01.webp",
            "image_url": "https://rsarchive.org/Lectures/GA207/English/AP1985/images/207-T01.webp",
            "lectures": [
                {"lecture_title": "Lecture I", "book_title": "Cosmosophy Vol. I (GA-207)",
                 "date": "1921-09-23", "location": "Dornach"},
                {"lecture_title": "Evil and the Power of Thought", "book_title": "Single Translation",
                 "date": "1921-09-23", "location": "Dornach"}]})

    def test_tafel_pdf_reads_what_is_written(self):
        from rsarchive import tafelpdf
        boards = images.record_tafeln({}, "207", self.row("Lecture I", "Cosmosophy Vol. I (GA-207)"),
                                      [self.tafel(1)])
        images.write_tafel_metadata("207", self.tmp.name, boards)
        [entry] = tafelpdf.collect(["207"], tafel_dir=self.tmp.name, db_path="")
        self.assertEqual(entry["sources"], ["metadata.json"])
        self.assertEqual(entry["lectures"], [{"title": "Lecture I", "date": "1921-09-23",
                                              "city": "Dornach", "book": "Cosmosophy Vol. I (GA-207)"}])

    def test_an_existing_file_keeps_its_boards_rows_and_hand_added_fields(self):
        import json
        os.makedirs(os.path.dirname(self.path))
        existing = [{"tafel_number": 1, "image_url": "old-url", "ga": 207, "local_path": "GA207/207-T01.jpg",
                     "lectures": [{"lecture_title": "Lecture I", "book_title": "Cosmosophy Vol. I (GA-207)",
                                   "date": "Unknown", "location": "Dornach"}],
                     "evidence": "Tafel 1 margin note, p. 12", "note": "checked by hand"},
                    {"tafel_number": 3, "image_url": "u3", "ga": 207, "lectures": []}]
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(existing, f)
        boards: dict = {}
        images.record_tafeln(boards, "207", self.row("Lecture I", "Cosmosophy Vol. I (GA-207)", date=""),
                             [self.tafel(1, "new/207-T01.webp"), self.tafel(2)])
        images.record_tafeln(boards, "207", self.row("Evil and the Power of Thought", "Single Translation"),
                             [self.tafel(1)])
        images.write_tafel_metadata("207", self.tmp.name, boards)
        data = self.read()
        self.assertEqual([b["tafel_number"] for b in data], [1, 2, 3])
        one = data[0]
        self.assertEqual((one["image_url"], one["local_path"], one["evidence"], one["note"]),
                         ("old-url", "GA207/207-T01.jpg", "Tafel 1 margin note, p. 12", "checked by hand"))
        self.assertEqual([(l["lecture_title"], l["date"]) for l in one["lectures"]],
                         [("Lecture I", "Unknown"), ("Evil and the Power of Thought", "1921-09-23")])

    def test_an_unchanged_file_is_not_rewritten(self):
        boards = images.record_tafeln({}, "207", self.row("Lecture I", "B"), [self.tafel(1)])
        images.write_tafel_metadata("207", self.tmp.name, boards)
        os.utime(self.path, (0, 0))
        images.write_tafel_metadata("207", self.tmp.name, boards)
        self.assertEqual(os.stat(self.path).st_mtime, 0)

    def test_no_boards_writes_nothing(self):
        self.assertIsNone(images.write_tafel_metadata("207", self.tmp.name, {}))
        self.assertFalse(os.path.exists(self.path))

    def test_a_file_that_is_not_a_list_is_left_alone(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as f:
            f.write('{"images": []}')
        boards = images.record_tafeln({}, "207", self.row("Lecture I", "B"), [self.tafel(1)])
        with self.assertRaises(ValueError):
            images.write_tafel_metadata("207", self.tmp.name, boards)
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(f.read(), '{"images": []}')


if __name__ == "__main__":
    unittest.main()
