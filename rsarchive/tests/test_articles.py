"""Unit tests for essays on rsarchive's /Articles/ pages.

Hermetic: ``fetch.fetch_html`` is stubbed with fixtures shaped like the GA 31 contents
page and essay page (2026-11). The properties worth protecting:
  * the contents table's four cells per essay give title, date, journal and number,
    although its rows have no <tr>;
  * an essay URL is looked up in /Articles/, not in the /Lectures/ index;
  * a page's title is never the site banner "The Rudolf Steiner Archive";
  * an essay gets no "Nth of K lectures" position line.
"""
from __future__ import annotations

import argparse
import unittest
from unittest import mock

from rsarchive import cli, fetch

BASE = "https://rsarchive.org/Articles/GA031/"
ESSAY = BASE + "English/SOL2024/44_Old_and_New_Moral_Concepts.html"

INDEX = """<html><body><h1>The Rudolf Steiner Archive</h1>
<div class="articleBox"><h2>Collected Essays on Cultural and Contemporary History<br/>1887–1901
<br/><small>GA 31</small></h2>
<table class="gaTable"><thead><tr><th>No.</th><th>Title</th><th>Date</th><th>Journal</th></tr>
</thead>
<td>43.</td><td><a href="/Articles/GA031/English/SOL2024/43_Other.html">Another Essay</a></td>
<td>1892-12-31</td><td><em>Die Zukunft</em> 2, 15</td>
<td>44.</td><td><a href="/Articles/GA031/English/SOL2024/44_Old_and_New_Moral_Concepts.html">Old
 and New Moral Concepts</a></td><td>1893-01-14</td><td><em>Die Zukunft</em> 2, 16</td>
</table></div></body></html>"""

PAGE = """<html><body><h1><a href="/">The Rudolf Steiner Archive</a></h1>
<div class="articleBox"><h2>Collected Essays<br><small>GA 31</small></h2>
<div class="container"><div class="English"><h3>44. Old and New Moral Concepts</h3>
<p>The word "modern" is on everyone's lips today.</p></div></div></div></body></html>"""


class ParseArticlesIndexTest(unittest.TestCase):
    def setUp(self):
        self.entries = fetch.parse_articles_index("031", INDEX, BASE)

    def test_each_numbered_cell_starts_an_essay(self):
        self.assertEqual([(e.position, e.count, e.title) for e in self.entries],
                         [(43, 2, "Another Essay"), (44, 2, "Old and New Moral Concepts")])

    def test_date_journal_and_volume_come_from_the_row(self):
        e = self.entries[1]
        self.assertEqual((e.url, e.date_iso, e.city), (ESSAY, "1893-01-14", "Die Zukunft 2, 16"))
        self.assertEqual(e.cycle_title,
                         "Collected Essays on Cultural and Contemporary History 1887–1901 (GA-031)")


class ResolveArticleUrlTest(unittest.TestCase):
    def test_an_essay_is_looked_up_in_its_articles_index(self):
        fetched = []

        def fake(url, timeout=10):
            fetched.append(url)
            return INDEX

        with mock.patch.object(fetch, "fetch_html", fake):
            e = fetch.resolve_url(ESSAY)
        self.assertEqual(fetched, [BASE])
        self.assertEqual((e.title, e.date_iso, e.position), ("Old and New Moral Concepts",
                                                             "1893-01-14", 44))

    def test_a_page_missing_from_its_index_is_not_titled_after_the_site(self):
        def fake(url, timeout=10):
            return PAGE if url == ESSAY else "<html><body></body></html>"

        with mock.patch.object(fetch, "fetch_html", fake):
            e = fetch.resolve_url(ESSAY)
        self.assertEqual(e.title, "44. Old and New Moral Concepts")


class ArticlePositionsTest(unittest.TestCase):
    def test_an_essay_has_no_lecture_position_line(self):
        args = argparse.Namespace(book=None, clause=[], collection_title=None,
                                  cycle_num=None, cycle_count=None, cycle_ga=None,
                                  cycle_title=None, subcycle=None)
        entry = fetch.parse_articles_index("031", INDEX, BASE)[1]
        pos = cli._build_positions(args, entry)
        self.assertIsNone(pos.primary)
        self.assertFalse(pos.clauses)


if __name__ == "__main__":
    unittest.main()
