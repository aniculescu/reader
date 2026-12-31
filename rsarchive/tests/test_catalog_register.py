"""Registering a built GA volume in the catalog, without its text."""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

from rsarchive import cli, fetch, models
from rsarchive.catalog import db, register
from rsarchive.fetch import IndexEntry

BASE = "https://rsarchive.org/Lectures/GA210/"
RSP = BASE + "English/RSP1991/"
SOL = BASE + "English/SOL/"
CYCLE = "Old and New Initiation Methods (GA-210)"

INDEX = """<html><body><h2>Old and New Initiation Methods<br/><small>GA 210</small></h2>
<table class="gaTable">
<td>1.</td><td><a href="/Lectures/GA210/English/RSP1991/19220101p01.html">Lecture I</a></td>
<td><a href="/Lectures/GA210/English/RSP1991/">Old and New Methods of Initiation</a><br/>
<small>Johanna Collis</small></td><td>1 Jan 1922</td><td>Dornach</td>
<td></td><td><a href="/Lectures/GA210/English/SOL/19220101p01.html">First Lecture</a></td>
<td><a href="/Lectures/GA210/">Old and New Initiation Methods</a><br/>
<small>Steiner Online Library</small></td><td></td><td></td>
</table></body></html>"""


def _row(book, leaf, title, date, city, translator, name, pos):
    return IndexEntry(ga="210", url=book + leaf, title=title,
                      book_title=f"{name}{translator} (GA-210)", book_url=book,
                      book_name=name, translator=translator, cycle_title=CYCLE,
                      cycle_url=BASE, date_iso=date, city=city, position=pos, count=6)


def index_rows():
    """Two translations; each prints its public lecture (19 Jan) last."""
    rsp = [("19220101p01.html", "Lecture I", "1922-01-01", "Dornach"),
           ("19220107p01.html", "Lecture II", "1922-01-07", "Dornach"),
           ("19220119p01.html", "Lecture III", "1922-01-19", "Mannheim")]
    sol = [("19220101p01.html", "First Lecture", "1922-01-01", ""),
           ("19220107p01.html", "Second Lecture", "1922-01-07", ""),
           ("19220119p01.html", "Third Lecture", "1922-01-19", "")]
    rows = [_row(RSP, *r, "Johanna Collis", "Old and New Methods of Initiation", 0)
            for r in rsp]
    rows += [_row(BASE + "English/SOL/", *r, "Steiner Online Library",
                  "Old and New Initiation Methods", 0) for r in sol]
    for row in rows[3:]:                 # the SOL rows' book link is the GA index itself
        row.book_url = BASE
    for i, row in enumerate(rows, 1):
        row.position = i
    return rows


def built_lectures(root):
    lectures = []
    for n, (leaf, title, date) in enumerate([("19220101p01.html", "First Lecture", "1922-01-01"),
                                             ("19220107p01.html", "Second Lecture", "1922-01-07"),
                                             ("19220119p01.html", "Third Lecture", "1922-01-19")], 1):
        lec = models.Lecture(
            ga="210", url=SOL + leaf, edition_path="English/SOL", title=title,
            cycle_title=CYCLE, cycle_url=BASE, date_iso=date, city="Dornach",
            summary="A detailed contents summary.",
            positions=models.Positions(mode=models.SUBTITLE_GA_VOLUME, primary=models.CycleRef(
                num=n, count=3, ga="210", title="Old and New Initiation Methods")),
            body=[models.Block.paragraph([models.Run(kind=models.RUN_TEXT,
                                                     text=f"Secret lecture text {n}.")])],
            footnotes=[models.Footnote(id=1, runs=[models.Run(kind=models.RUN_TEXT,
                                                              text="A secret note.")])])
        if n == 1:
            lec.images = models.Images(
                sketches=[models.Image(kind=models.IMAGE_SKETCH, num=1, url=SOL + "images/210-01.webp",
                                       filename="210-01.png",
                                       local_path=os.path.join(root, "rsarchive_tafeln/GA210/210-01.png"))],
                tafeln=[models.Image(kind=models.IMAGE_TAFEL, num=1, url=BASE + "images/210-T01.webp",
                                     filename="210-T01.webp",
                                     local_path=os.path.join(root, "rsarchive_tafeln/GA210/210-T01.webp"))])
        lectures.append(lec)
    return lectures


class RegisterVolumeTest(unittest.TestCase):
    def setUp(self):
        self.conn = db.init_db(":memory:", seed=False)
        self.root = tempfile.mkdtemp()
        self.conn.execute("INSERT INTO volumes (ga, title_en) VALUES ('210', 'Ancient and Modern')")
        self.conn.execute(
            "INSERT INTO lectures (ga, url, title_en, date_iso, city, edition_path, cycle_title) "
            "VALUES ('210', ?, 'Lecture I', '1922-01-01', 'Dornach', 'English/RSP1991', "
            "'Old and New Methods of Initiation')", (RSP + "19220101p01.html",))
        self.conn.commit()
        self.report = self.register()

    def register(self, ga="210"):
        return register.register_volume(self.conn, ga, built_lectures(self.root), index_rows(),
                                        title="Old and New Initiation Methods", root=self.root)

    def rows(self, sql, *args):
        return [tuple(r) for r in self.conn.execute(sql, args).fetchall()]

    def test_no_lecture_text_reaches_the_catalog(self):
        self.assertEqual(self.rows("SELECT COUNT(*) FROM lectures WHERE body_json NOT IN ('', '[]') "
                                   "OR footnotes_json NOT IN ('', '[]') OR summary != ''"), [(0,)])
        self.assertEqual(self.report["with_text"], 0)
        dump = "\n".join(self.conn.iterdump())
        self.assertNotIn("Secret lecture text", dump)
        self.assertNotIn("A secret note", dump)
        self.assertNotIn("detailed contents summary", dump)

    def test_the_volume_is_curated_and_its_blanks_filled(self):
        self.assertEqual(self.rows("SELECT title_en, date_range, locations, curated FROM volumes"),
                         [("Ancient and Modern", "1 Jan – 19 Jan 1922", "Dornach, Mannheim", 1)])

    def test_every_translation_is_listed_and_ranked_within_itself(self):
        got = self.rows("SELECT edition_path, seq_in_volume, title_en, city, translator "
                        "FROM lectures ORDER BY edition_path, seq_in_volume")
        self.assertEqual(got, [
            ("English/RSP1991", 1, "Lecture I", "Dornach", "Johanna Collis"),
            ("English/RSP1991", 2, "Lecture II", "Dornach", "Johanna Collis"),
            ("English/RSP1991", 3, "Lecture III", "Mannheim", "Johanna Collis"),
            ("English/SOL", 1, "First Lecture", "Dornach", "Steiner Online Library"),
            ("English/SOL", 2, "Second Lecture", "Dornach", "Steiner Online Library"),
            ("English/SOL", 3, "Third Lecture", "Mannheim", "Steiner Online Library")])

    def test_stored_values_win_over_the_index(self):
        self.assertEqual(self.rows("SELECT cycle_title FROM lectures WHERE url = ?",
                                   RSP + "19220101p01.html"),
                         [("Old and New Methods of Initiation",)])

    def test_each_translation_keeps_its_printed_order(self):
        cycles = self.rows("SELECT url, title, kind, lecture_count, curated FROM cycles ORDER BY url")
        self.assertEqual(cycles, [(BASE, "Old and New Initiation Methods", "ga_volume", 3, 1),
                                  (RSP, "Old and New Methods of Initiation", "ga_volume", 3, 0)])
        members = self.rows("SELECT m.position, m.date_iso, m.lecture_id IS NOT NULL "
                            "FROM cycle_members m JOIN cycles c ON c.id = m.cycle_id "
                            "WHERE c.url = ? ORDER BY m.position", RSP)
        self.assertEqual(members, [(1, "1922-01-01", 1), (2, "1922-01-07", 1), (3, "1922-01-19", 1)])

    def test_positions_and_images_are_kept_with_relative_paths(self):
        pos, images = self.conn.execute(
            "SELECT positions_json, images_json FROM lectures WHERE url = ?",
            (SOL + "19220101p01.html",)).fetchone()
        self.assertEqual(json.loads(pos)["primary"]["num"], 1)
        self.assertNotIn(self.root, images)
        self.assertIn("rsarchive_tafeln/GA210/210-01.png", images)
        self.assertEqual(self.rows("SELECT tafel_num, image_path FROM tafeln"),
                         [(1, "rsarchive_tafeln/GA210/210-T01.webp")])

    def test_references_come_from_text_in_memory(self):
        seen = []
        with mock.patch("rsarchive.catalog.refs.extract_references",
                        side_effect=lambda conn, lid, body_text, footnotes: seen.append(
                            (body_text, len(footnotes))) or 0):
            self.register()
        self.assertEqual(seen[0], ("Secret lecture text 1.", 1))

    def test_registering_again_changes_nothing(self):
        again = self.register()
        self.assertEqual((again["new_lectures"], again["new_refs"], again["lectures"]), (0, 0, 6))
        self.assertEqual(self.rows("SELECT COUNT(*) FROM cycles"), [(2,)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM tafeln"), [(1,)])

    def test_a_padded_index_token_is_stored_unpadded(self):
        conn = db.init_db(":memory:", seed=False)
        rows = index_rows()
        for row in rows:
            row.ga = "090a"
        lectures = built_lectures(self.root)
        for lec in lectures:
            lec.ga = "090a"
        register.register_volume(conn, "090a", lectures, rows, title="T", root=self.root)
        self.assertEqual([tuple(r) for r in conn.execute("SELECT DISTINCT ga FROM lectures")],
                         [("90a",)])


class DateRangeTest(unittest.TestCase):
    def test_one_year_and_two(self):
        self.assertEqual(register.date_range(["1922-03-19", "1922-01-01"]), "1 Jan – 19 Mar 1922")
        self.assertEqual(register.date_range(["1921-12-30", "1922-01-02"]), "30 Dec 1921 – 2 Jan 1922")
        self.assertEqual(register.date_range(["1922-01-01"]), "1 Jan 1922")
        self.assertEqual(register.date_range([""]), "")


class IndexCreditTest(unittest.TestCase):
    def test_the_book_cell_gives_book_and_translator_apart(self):
        rows = fetch.parse_ga_index("210", INDEX, BASE)
        self.assertEqual([(r.book_name, r.translator) for r in rows],
                         [("Old and New Methods of Initiation", "Johanna Collis"),
                          ("Old and New Initiation Methods", "Steiner Online Library")])

    def test_the_book_title_leaves_out_the_translator(self):
        rows = fetch.parse_ga_index("210", INDEX, BASE)
        self.assertEqual([r.book_title for r in rows],
                         ["Old and New Methods of Initiation (GA-210)",
                          "Old and New Initiation Methods (GA-210)"])

    def test_a_row_without_a_city_borrows_the_same_dates(self):
        rows = index_rows()
        fetch.borrow_cities(rows, rows[3:])
        self.assertEqual([r.city for r in rows[3:]], ["Dornach", "Dornach", "Mannheim"])


class IndexHrefTest(unittest.TestCase):
    def test_a_lecture_named_by_its_date_alone_is_read(self):
        index = """<html><body><h2>The Apocalypse<br/><small>GA 346</small></h2>
<table class="gaTable">
<td>1.</td><td><a href="/Lectures/GA346/English/SOL/19240905.html">First Lecture</a></td>
<td><a href="/Lectures/GA346/">The Apocalypse</a><br/><small>Steiner Online Library</small></td>
<td>5 Sep 1924</td><td>Dornach</td>
<td>2.</td><td><a href="/Lectures/GA346/English/SOL/1924.html">Contents</a></td>
<td><a href="/Lectures/GA346/">The Apocalypse</a></td><td></td><td></td>
</table></body></html>"""
        rows = fetch.parse_ga_index("346", index, "https://rsarchive.org/Lectures/GA346/")
        self.assertEqual([(r.title, r.date_iso) for r in rows], [("First Lecture", "1924-09-05")])


class DocxCatalogFlagTest(unittest.TestCase):
    def run_docx(self, *argv):
        args = cli.build_parser().parse_args(["docx", "--out", "x.docx", *argv])
        err = io.StringIO()
        with redirect_stderr(err):
            return args.func(args), err.getvalue()

    def test_catalog_registers_ga_volumes_only(self):
        code, err = self.run_docx("--url", SOL + "19220101p01.html", "--catalog")
        self.assertEqual(code, 2)
        self.assertIn("--catalog registers GA volumes", err)

    def test_volume_order_needs_a_ga(self):
        code, err = self.run_docx("--url", SOL + "19220101p01.html", "--volume-order")
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
