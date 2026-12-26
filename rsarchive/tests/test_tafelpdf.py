"""Unit tests for rsarchive.tafelpdf — the blackboard-drawing (Tafel) print PDF.

Hermetic: a throwaway catalog and image folder in a temp dir; no network, never the
canonical catalog.db. The properties worth protecting are these:
  * boards are gathered from the catalog, then metadata.json, then bare files;
  * a lecture is never listed twice for one board, though each edition of it is;
  * odd GA spellings and zero-padded folders work;
  * OCR and translation stay off unless asked for;
  * a context file can add boards from plain images, their keys and lectures;
  * the Paper Pro layout keeps its text inside the safe area and is named GA-<n>.pdf.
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

    def test_each_edition_of_a_lecture_keeps_its_line(self):
        meta = [{"tafel_number": 1, "lectures": [
                    {"lecture_title": "Night Consciousness", "date": "1922-03-24", "book_title": "Sun Mysteries"},
                    {"lecture_title": "First Lecture", "date": "1922-03-24", "book_title": "Other Edition"}]},
                {"tafel_number": 2, "lectures": [
                    {"lecture_title": "Lecture I", "date": "1921-09-23", "book_title": "Cosmosophy I"},
                    {"lecture_title": "Evil and the Power of Thought", "date": "1921-09-23",
                     "book_title": "Single Translation"},
                    {"lecture_title": "Lecture I", "date": "1921-09-23", "book_title": "Cosmosophy I"}]}]
        os.makedirs(os.path.join(self.tafeln, "GA211"))
        with open(os.path.join(self.tafeln, "GA211", "metadata.json"), "w") as f:
            json.dump(meta, f)
        two, one = self.collect("211")
        # One source's rows of a date are the editions that print the board: each keeps
        # its line, once. The catalog's lecture stands for every row of its date.
        self.assertEqual([l["book"] for l in two["lectures"]], ["Cosmosophy I", "Single Translation"])
        self.assertEqual([l["title"] for l in one["lectures"]], ["Night-Time Consciousness"])
        self.assertNotIn("_origins", one)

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
        self.assertEqual((kw["layout"], kw["context"], kw["font_dir"], kw["profile"]), ("print", None, None, None))
        cli.main(["tafel-pdf", "--ga", "211", "--enhance", "epaper"])
        self.assertEqual(self.calls[-1][1]["profile"], "epaper")
        cli.main(["tafel-pdf", "--ga", "211", "--translate"])
        self.assertEqual((self.calls[-1][1]["ocr"], self.calls[-1][1]["translate"]), (True, True))

    def test_paperpro_with_a_context_and_no_ga(self):
        cli.main(["tafel-pdf", "--layout", "paperpro", "--context", "ctx.json", "--font-dir", "fonts"])
        gas, kw = self.calls[-1]
        self.assertEqual((gas, kw["layout"], kw["context"], kw["font_dir"]),
                         (None, "paperpro", "ctx.json", "fonts"))
        self.assertEqual(cli.main(["tafel-pdf", "--ga", "229", "--layout", "paperpro", "--ocr"]), 2)


class BuildTest(unittest.TestCase):
    def test_epaper_darkens_the_paper_and_keeps_every_hue(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("needs Pillow")
        import colorsys
        board = Image.new("RGB", (200, 120), (120, 105, 100))        # brownish paper
        chalk = {"white": ((235, 232, 230), 20), "blue": ((150, 160, 200), 80), "yellow": ((200, 190, 120), 140)}
        for rgb, x in chalk.values():
            board.paste(rgb, (x, 20, x + 20, 100))
        out = tafelpdf._enhance_epaper(board)
        paper = out.getpixel((5, 5))
        self.assertLessEqual(max(paper), 70)                            # was 120, 105, 100
        self.assertLessEqual(max(paper) - min(paper), 4)                # neutral, not brown
        white = out.getpixel((30, 60))
        self.assertGreaterEqual(min(white), 220)
        self.assertLessEqual(max(white) - min(white), 15)              # still white, not cyan
        for name in ("blue", "yellow"):
            rgb, x = chalk[name]
            h0, s0, _ = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
            h1, s1, _ = colorsys.rgb_to_hsv(*(c / 255 for c in out.getpixel((x + 10, 60))))
            self.assertLess(abs(h1 - h0) * 360, 10, name)               # the same colour ...
            self.assertGreater(s1, s0 * 1.8, name)                     # ... made stronger

    def test_epaper_leaves_a_light_ground_to_the_print_enhancement(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("needs Pillow")
        sketch = Image.new("RGB", (80, 60), (240, 236, 228))
        sketch.paste((40, 40, 90), (20, 20, 60, 30))
        self.assertEqual(tafelpdf._enhance_epaper(sketch).tobytes(), tafelpdf._enhance(sketch).tobytes())

    def test_a_narrow_board_fits_the_wide_boards_page(self):
        self.assertEqual(tafelpdf.box_aspect([0.66, 0.68, 1.7]), 0.68)
        self.assertEqual(tafelpdf.box_aspect([1.4]), 1.4)
        self.assertEqual(tafelpdf.fit(0.5, 8.0, 5.0), (8.0, 4.0))
        self.assertEqual(tafelpdf.fit(2.0, 8.0, 5.0), (2.5, 5.0))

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


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    return path


class ContextTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.ctx_path = write_json(os.path.join(self.dir, "work", "ctx.json"), {
            "ga": "GA 229",
            "boards": {"1": "Key one.",
                       "T02": {"key": "Key two.", "image": "photos/b2.jpg",
                               "lecture": "Second Lecture", "date": "1923-10-06"},
                       "9": {"key": "No image, not collected."}}})

    def test_load_normalises_numbers_keys_and_paths(self):
        ctx = tafelpdf.load_context(self.ctx_path)
        self.assertEqual(ctx["ga"], "229")
        self.assertEqual(sorted(ctx["boards"]), [1, 2, 9])
        self.assertEqual(ctx["boards"][1], {"key": "Key one."})
        self.assertEqual(ctx["boards"][2]["image"], os.path.join(self.dir, "work", "photos", "b2.jpg"))

    def test_apply_adds_boards_keys_and_lectures(self):
        ctx = tafelpdf.load_context(self.ctx_path)
        collected = [{"ga": "229", "tafel_number": 1, "path": "a.webp", "sources": ["file"], "lectures": []},
                     {"ga": "229", "tafel_number": 2, "path": "b.webp", "sources": ["catalog"],
                      "lectures": [{"title": "II", "date": "1923-10-06", "city": "Dornach", "book": "B"},
                                   {"title": "Other", "date": "1923-10-07", "city": "", "book": "C"}]}]
        logged = []
        merged = tafelpdf.apply_context(collected, ctx, log=logged.append)
        two, one = merged            # dated boards first
        self.assertEqual((one["key"], one["path"], one["sources"]), ("Key one.", "a.webp", ["file", "context"]))
        self.assertEqual(two["path"], ctx["boards"][2]["image"])
        self.assertEqual(two["lectures"][0], {"title": "Second Lecture", "date": "1923-10-06",
                                              "city": "Dornach", "book": "B"})
        self.assertEqual([l["title"] for l in two["lectures"]], ["Second Lecture", "Other"])
        self.assertIn("context board 9", logged[0])

    def test_a_context_board_with_an_image_needs_no_sources(self):
        ctx = tafelpdf.load_context(self.ctx_path)
        [board] = tafelpdf.apply_context([], ctx, log=lambda *_: None)
        self.assertEqual((board["ga"], board["tafel_number"], board["key"]), ("229", 2, "Key two."))

    def test_run_takes_the_volume_from_the_context(self):
        with self.assertRaises(SystemExit) as e:
            tafelpdf.run(["210"], context=self.ctx_path, log=lambda *_: None)
        self.assertIn("GA 229", str(e.exception))
        with self.assertRaises(SystemExit):
            tafelpdf.run(["210", "229"], layout="paperpro", log=lambda *_: None)
        with self.assertRaises(SystemExit):
            tafelpdf.run([], log=lambda *_: None)

    def test_output_names(self):
        self.assertEqual(os.path.basename(tafelpdf.default_output(["229"])), "tafeln_GA229.pdf")
        self.assertEqual(os.path.basename(tafelpdf.default_output(["GA 229"], layout="paperpro")), "GA-229.pdf")

    def test_cover_and_key_text(self):
        measure = len
        self.assertEqual(tafelpdf.wrap_text("aa bb cc", 5, measure), ["aa bb", "cc"])
        with self.assertRaises(ValueError):
            tafelpdf.wrap_text("toolongword", 5, measure)
        entries = [{"lectures": [{"book": "Course of the Year (GA-229)"}]}]
        self.assertEqual(tafelpdf.cover_lines({}, entries, len, len, 12), (["Course of", "the Year"], []))
        self.assertEqual(tafelpdf.cover_lines({"title": ["A", "B"], "subtitle": "c d"}, entries, len, len, 2),
                         (["A", "B"], ["c", "d"]))
        lec = [{"title": "RSP", "book": "X"}, {"title": "SOL", "book": "Y"}]
        self.assertEqual(tafelpdf.edition_lecture({"lectures": lec}, "Y")["title"], "SOL")
        self.assertEqual(tafelpdf.edition_lecture({"lectures": lec}, None)["title"], "RSP")

    def test_a_list_key_is_set_as_german_colon_english_items(self):
        measure = lambda font, s: len(s)
        lines = tafelpdf.key_layout([["Wärme", "warmth"], "At right", ["Salzbildung", "salt formation"]],
                                    "Date: 1923.", 30, measure)     # items get 30 - 12
        self.assertEqual([l[0] for l in lines],
                         ["English key", "Wärme : warmth", "At right", "Salzbildung : salt", "formation",
                          "Date: 1923."])
        self.assertEqual([l[1] for l in lines][:3], ["PhilosopherBold", "Philosopher", "PhilosopherBold"])
        indent = tafelpdf.PP_LIST_INDENT
        self.assertEqual([(l[2], l[3]) for l in lines],
                         [(0, False), (indent, True), (0, False), (indent, True), (indent, False), (0, False)])
        self.assertEqual([l[0] for l in tafelpdf.key_layout("Wärme = warmth.", "Date.", 99, measure)],
                         ["English key: Wärme = warmth. Date."])
        self.assertEqual(tafelpdf.key_layout(None, None, 99, measure), [])

    def test_a_long_header_wraps_at_single_spaces_only(self):
        head = "Tafel 01  |  GA 353  |  The Effect of the Cemetery Atmosphere"
        self.assertEqual(tafelpdf.header_lines(head, 99, len), [head])
        lines = tafelpdf.header_lines(head, 40, len)
        self.assertEqual(lines, ["Tafel 01  |  GA 353  |  The Effect of", "the Cemetery Atmosphere"])
        self.assertEqual(" ".join(lines), head)

    def test_a_malformed_key_item_is_refused(self):
        path = write_json(os.path.join(self.dir, "bad.json"), {"boards": {"1": {"key": [["only German"]]}}})
        with self.assertRaises(ValueError):
            tafelpdf.load_context(path)
        path = write_json(os.path.join(self.dir, "bad2.json"), {"boards": {"1": {"enhance": "vivid"}}})
        with self.assertRaises(ValueError):
            tafelpdf.load_context(path)

    def test_a_board_can_override_the_enhancement(self):
        path = write_json(os.path.join(self.dir, "o.json"), {"ga": "229", "boards": {"1": {"enhance": "print"}}})
        [board] = tafelpdf.apply_context([{"ga": "229", "tafel_number": 1, "path": "a.webp", "sources": [],
                                           "lectures": []}], tafelpdf.load_context(path), log=lambda *_: None)
        self.assertEqual(board["enhance"], "print")


class PaperProBuildTest(unittest.TestCase):
    def setUp(self):
        try:
            from PIL import Image
            import reportlab
        except ImportError:
            self.skipTest("needs Pillow and reportlab")
        self.dir = tempfile.mkdtemp()
        self.fonts = os.path.join(self.dir, "fonts")
        os.makedirs(self.fonts)
        vera = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
        for src, dst in (("Vera.ttf", "Philosopher-Regular.ttf"), ("VeraBd.ttf", "Philosopher-Bold.ttf")):
            with open(os.path.join(vera, src), "rb") as f, open(os.path.join(self.fonts, dst), "wb") as g:
                g.write(f.read())
        photos = os.path.join(self.dir, "photos")
        os.makedirs(photos)
        Image.new("RGB", (60, 40), "black").save(os.path.join(photos, "wide.png"))
        Image.new("RGB", (40, 80), "black").save(os.path.join(photos, "tall.png"))
        self.ctx = {"ga": "999", "title": ["A Title"], "subtitle": ["A subtitle"],
                    "boards": {"1": {"image": "photos/wide.png", "key": "A short key.",
                                     "lecture": "First Lecture", "date": "1920-01-01", "place": "Dornach",
                                     "book": "Book (GA-999)"},
                               "3": {"image": "photos/wide.png", "note": "Date.",
                                     "key": [["Wärme", "warmth"], "At right", ["Salzbildung", "salt formation"]],
                                     "lecture": "Third Lecture", "date": "1920-01-03"},
                               "2": {"image": "photos/tall.png", "key": "word " * 120,
                                     "lecture": "A Second Lecture With a Title Far Too Long for One Header Line",
                                     "date": "1920-01-02"}}}

    def build(self, ctx):
        path = write_json(os.path.join(self.dir, "ctx.json"), ctx)
        out = os.path.join(self.dir, "GA-999.pdf")
        logged = []
        n = tafelpdf.run(None, context=path, layout="paperpro", out=out, font_dir=self.fonts,
                         tafel_dir=os.path.join(self.dir, "none"), db_path=os.path.join(self.dir, "none.db"),
                         dpi=50, log=logged.append)
        return n, out, logged

    def test_images_and_context_make_the_edition(self):
        n, out, logged = self.build(self.ctx)
        self.assertEqual(n, 3)
        with open(out, "rb") as f:
            data = f.read()
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertIn(b"509.345 679.1266", data.replace(b"  ", b" "))
        self.assertIn(b"GA-999: Book - Blackboard Drawings", data)
        self.assertTrue(any("photo reduced" in line for line in logged), logged)

    def test_cover_text_must_fit_above_the_band(self):
        self.build(dict(self.ctx, title=["One", "Two"], subtitle=["3", "4", "5", "6"]))   # as GA 210
        ctx = dict(self.ctx, title=["One", "Two", "Three"], subtitle=["4", "5", "6"])
        with self.assertRaises(ValueError):
            self.build(ctx)
        ctx = dict(self.ctx, title=["A line far too long for the cover of the tablet"])
        with self.assertRaises(ValueError):
            self.build(ctx)

    def test_missing_font_is_a_clear_message(self):
        real, tafelpdf.FONT_DIRS = tafelpdf.FONT_DIRS, ()
        env = os.environ.pop("RSARCHIVE_FONT_DIR", None)
        try:
            with self.assertRaises(SystemExit) as e:
                tafelpdf.find_fonts(os.path.join(self.dir, "photos"))
            self.assertIn("--font-dir", str(e.exception))
        finally:
            tafelpdf.FONT_DIRS = real
            if env is not None:
                os.environ["RSARCHIVE_FONT_DIR"] = env


if __name__ == "__main__":
    unittest.main()
