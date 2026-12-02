"""Unit tests for rsarchive.tafelpdf — the blackboard-drawing (Tafel) print PDF.

Hermetic: a throwaway catalog and image folder in a temp dir; no network, never the
canonical catalog.db. The properties worth protecting are these:
  * boards are gathered from the catalog, then metadata.json, then bare files;
  * a lecture is never listed twice for one board;
  * odd GA spellings and zero-padded folders work;
  * OCR and translation stay off unless asked for.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from rsarchive import cli, tafelpdf
from rsarchive.catalog import db


def touch(path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"image")


class CollectTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.tafeln = os.path.join(self.dir, "rsarchive_tafeln")
        self.db = os.path.join(self.dir, "catalog.db")
        conn = db.init_db(self.db, seed=False)
        conn.execute("INSERT INTO volumes(ga, title_en) VALUES('211', 'Vol')")
        conn.execute("INSERT INTO lectures(ga, url, title_en, date_iso, city, book_title) "
                     "VALUES('211', 'http://a', 'Night-Time Consciousness', '1922-03-24', 'Dornach', 'Sun Mysteries')")
        conn.execute("INSERT INTO tafeln(lecture_id, ga, tafel_num) VALUES(1, '211', 1)")
        conn.commit()
        conn.close()

    def collect(self, *gas):
        return tafelpdf.collect(list(gas), tafel_dir=self.tafeln, db_path=self.db)

    def test_catalog_board_with_its_lecture(self):
        touch(os.path.join(self.tafeln, "GA211", "211-T01.webp"))
        [board] = self.collect("211")
        self.assertEqual(board["sources"], ["catalog", "file"])
        self.assertEqual(board["lectures"], [{"title": "Night-Time Consciousness", "date": "1922-03-24",
                                              "city": "Dornach", "book": "Sun Mysteries"}])
        self.assertTrue(board["path"].endswith("GA211/211-T01.webp"))

    def test_metadata_adds_boards_and_lectures_without_duplicates(self):
        meta = [{"tafel_number": 1, "lectures": [
                    {"lecture_title": "Night Consciousness", "date": "1922-03-24", "location": "Dornach"},
                    {"lecture_title": "A later lecture", "date": "1922-03-25", "location": "Dornach"}]},
                {"tafel_number": 2, "lecture_title": "Old format", "date": "1922-03-26", "location": "Dornach"}]
        touch(os.path.join(self.tafeln, "GA211", "211-T01.webp"))
        with open(os.path.join(self.tafeln, "GA211", "metadata.json"), "w") as f:
            json.dump(meta, f)
        one, two = self.collect("211")
        self.assertEqual([l["title"] for l in one["lectures"]], ["Night-Time Consciousness", "A later lecture"])
        self.assertEqual(two["lectures"][0]["title"], "Old format")
        self.assertEqual(two["sources"], ["metadata.json"])

    def test_bare_files_zero_padded_folder_and_preferred_format(self):
        touch(os.path.join(self.tafeln, "GA011", "011-T03.webp"))
        touch(os.path.join(self.tafeln, "GA011", "011-T03.jpeg"))
        [board] = tafelpdf.collect(["GA 11"], tafel_dir=self.tafeln, db_path=self.db, preferred_format="jpeg")
        self.assertEqual((board["ga"], board["tafel_number"], board["sources"]), ("11", 3, ["file"]))
        self.assertTrue(board["path"].endswith("011-T03.jpeg"))

    def test_sorted_by_earliest_lecture_date(self):
        os.makedirs(os.path.join(self.tafeln, "GA170"))
        with open(os.path.join(self.tafeln, "GA170", "metadata.json"), "w") as f:
            json.dump([{"tafel_number": 1, "lectures": [{"lecture_title": "x", "date": "1916-07-29"}]}], f)
        self.assertEqual([b["ga"] for b in self.collect("211", "170")], ["170", "211"])

    def test_missing_catalog_and_unknown_volume(self):
        self.assertEqual(tafelpdf.collect(["68a"], tafel_dir=self.tafeln, db_path=os.path.join(self.dir, "none.db")), [])

    def test_normalize_ga(self):
        self.assertEqual([tafelpdf.normalize_ga(g) for g in ("GA 207", "068A", 211, "277d")],
                         ["207", "68a", "211", "277d"])


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.real_run = tafelpdf.run
        tafelpdf.run = lambda gas, **kw: self.calls.append((gas, kw)) or 1

    def tearDown(self):
        tafelpdf.run = self.real_run

    def test_ocr_and_translation_are_opt_in(self):
        cli.main(["tafel-pdf", "--ga", "211", "--ga", "227"])
        gas, kw = self.calls[-1]
        self.assertEqual((gas, kw["ocr"], kw["translate"], kw["enhance"]), (["211", "227"], False, False, True))
        cli.main(["tafel-pdf", "--ga", "211", "--translate"])
        self.assertEqual((self.calls[-1][1]["ocr"], self.calls[-1][1]["translate"]), (True, True))


class BuildTest(unittest.TestCase):
    def test_pdf_or_a_clear_message(self):
        try:
            import PIL  # noqa: F401
            import reportlab  # noqa: F401
        except ImportError:
            with self.assertRaises(SystemExit) as e:
                tafelpdf.build_pdf([{"path": "x", "ga": "1", "tafel_number": 1, "lectures": []}], "out.pdf")
            self.assertIn("uv run --with pillow --with reportlab", str(e.exception))
            return
        from PIL import Image
        d = tempfile.mkdtemp()
        path = os.path.join(d, "211-T01.png")
        Image.new("RGB", (60, 40), "black").save(path)
        out = os.path.join(d, "t.pdf")
        n = tafelpdf.build_pdf([{"path": path, "ga": "211", "tafel_number": 1,
                                 "lectures": [{"title": "T", "date": "1922-03-24", "city": "Dornach", "book": ""}]}],
                               out, dpi=50, log=lambda *_: None)
        self.assertEqual(n, 1)
        with open(out, "rb") as f:
            self.assertEqual(f.read(4), b"%PDF")


if __name__ == "__main__":
    unittest.main()
