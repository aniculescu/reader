#!/usr/bin/env python3
"""Unit tests for rsarchive.parse (HTML -> Lecture body extraction).

These port the hard-won edge cases proven in ~/.claude/scripts/add_lecture.py
(extract_content / italic_runs / tokenize_runs) and the `div.English` selector
idea from the old TypeScript scraper's lecture.ts, asserted against the model objects
defined in rsarchive.models.

Hermetic: every fixture is a tiny HTML document that the test WRITES to a
temporary directory and reads back — no network, no checked-in fixture files.

Coverage (as required):
  * div.English extraction (prefer the clean English column)
  * footer / sidebar cutoff drops DONATE + Calendar-of-the-Soul (COTS) boilerplate
  * a single inline footnote  (<sup class="footnote">N<span class="footnoteText">…)
  * a multi-line <blockquote> verse  (vs a single-line blockquote -> ordinary body)

Run with:  python3 -m unittest
"""

import os
import sys
import tempfile
import unittest

# Make the `rsarchive` package importable when the suite is launched via
# `python3 -m unittest` from any working directory.  tests/ -> rsarchive/ -> reader/
_HERE = os.path.dirname(os.path.abspath(__file__))
_READER = os.path.dirname(os.path.dirname(_HERE))
if _READER not in sys.path:
    sys.path.insert(0, _READER)

from rsarchive.models import (  # noqa: E402
    BLOCK_PARAGRAPH,
    BLOCK_VERSE,
    RUN_FOOTNOTE,
    RUN_ITALIC,
    RUN_TEXT,
)
from rsarchive.parse import extract_body, italic_runs  # noqa: E402


# --------------------------------------------------------------------------- helpers

def para_text(block):
    """Concatenated visible text of a paragraph Block (footnote refs skipped)."""
    return "".join(r.text for r in block.runs if r.kind != RUN_FOOTNOTE)


def all_text(blocks):
    """Flattened text of every block, verse lines included."""
    chunks = []
    for b in blocks:
        if b.type == BLOCK_VERSE:
            chunks.append(" / ".join(b.lines))
        else:
            chunks.append(para_text(b))
    return "\n".join(chunks)


def paragraphs(blocks):
    return [b for b in blocks if b.type == BLOCK_PARAGRAPH]


def verses(blocks):
    return [b for b in blocks if b.type == BLOCK_VERSE]


class ParseTestBase(unittest.TestCase):
    """Writes named HTML fixtures to a temp dir and extracts from the saved files."""

    fixtures = {}  # name -> html string; overridden per subclass

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="rsarchive_fixtures_")
        self.addCleanup(self._tmp.cleanup)
        self._paths = {}
        for name, html in self.fixtures.items():
            path = os.path.join(self._tmp.name, name + ".html")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(html)
            self._paths[name] = path

    def extract(self, name):
        """Read a saved fixture from disk and run extract_body on it."""
        with open(self._paths[name], "r", encoding="utf-8") as fh:
            page_html = fh.read()
        return extract_body(page_html)


# ------------------------------------------------------------------- div.English

class TestMath(unittest.TestCase):
    """GA 295's MathJax: equations set between paragraphs are kept, and the LaTeX reads as
    text."""

    PAGE = ('<html><body><div class="contentBegins"><p>If we subtract \\(b\\) from '
            '\\(a\\), we get \\(r_1.\\)</p>\n\n$$r_1 = a - b$$\n\n'
            '<p>$$Z = \\frac{K \\cdot P \\cdot T}{100}$$</p>'
            '<p>\\(a \\cdot a = a^2, \\frac{a}{b} = n\\)</p></div></body></html>')

    def test_every_equation_is_kept_as_readable_text(self):
        blocks, _ = extract_body(self.PAGE)
        self.assertEqual(["".join(r.text for r in b.runs) for b in blocks],
                         ["If we subtract b from a, we get r₁.", "r₁ = a - b",
                          "Z = (K · P · T)/100", "a · a = a², a/b = n"])


class TestDivEnglishExtraction(ParseTestBase):
    """Prefer the clean div.English column; ignore the German column, short
    paragraphs (<40 chars), and out-of-column boilerplate."""

    fixtures = {
        "english": (
            "<html><body>"
            # top prev/next nav must NOT bound the body (no <p>, so ignored anyway)
            '<div class="lectureNav">Previous | Next</div>'
            '<div class="English">'
            "<p>This is the first English paragraph and it is comfortably longer "
            "than forty characters, so it is kept.</p>"
            "<p>Too short.</p>"
            "<p>Here is the second substantial English paragraph, also well beyond "
            "the forty character minimum length.</p>"
            "</div>"
            # German column: must be excluded entirely by the div.English selection.
            '<div class="German">'
            "<p>Das ist der deutsche Text und die Sprache, die nicht das ist, was "
            "wir hier haben wollen.</p>"
            "</div>"
            # sidebar + footer boilerplate outside the English column
            '<div class="COTS-sidebar"><p>Calendar of the Soul verse sidebar text '
            "that should never appear in the body output.</p></div>"
            '<div class="footerContact"><p>DONATE to the Steiner Online Library, '
            "PO Box 400 &copy; 2024.</p></div>"
            "</body></html>"
        ),
    }

    def test_only_english_paragraphs_kept(self):
        blocks, footnotes = self.extract("english")
        self.assertEqual([], footnotes)
        paras = paragraphs(blocks)
        # exactly the two long English paragraphs; short one and German dropped
        self.assertEqual(2, len(paras), all_text(blocks))
        self.assertEqual(len(blocks), len(paras), "no verse/other blocks expected")
        self.assertTrue(para_text(paras[0]).startswith("This is the first English"))
        self.assertIn("second substantial English paragraph", para_text(paras[1]))

    def test_german_and_boilerplate_excluded(self):
        blocks, _ = self.extract("english")
        text = all_text(blocks)
        self.assertNotIn("deutsche", text)
        self.assertNotIn("Sprache", text)
        self.assertNotIn("Calendar of the Soul", text)
        self.assertNotIn("DONATE", text)
        self.assertNotIn("Too short", text)

    def test_all_runs_are_plain_text(self):
        blocks, _ = self.extract("english")
        for b in paragraphs(blocks):
            for r in b.runs:
                self.assertEqual(RUN_TEXT, r.kind)


# ----------------------------------------------------- footer / sidebar cutoff

DE1 = 'Wenn wir nunmehr etwas zurückblicken auf das heute vormittag Gesagte, dann werden wir die Verhältnisse des Saturn und der Sonne nicht mehr so ansehen.'
DE2 = 'Welche Kraft ist es denn eigentlich, die da in den Geistern der Persönlichkeit auf dem alten Saturn wirksam ist und sich nicht zeigt.'
EN1 = 'If we now look back a little on what was said this morning, then the circumstances of Saturn and the Sun will no longer appear the same to us.'
EN2 = 'What, then, is the force that actually prevails in the spirits of personality on ancient Saturn and does not reveal itself to us there?'


class TestGermanFirstLayout(ParseTestBase):
    """The German original may come FIRST, with the translation printed beneath it.

    GA-110's fourth and fifth lectures are published that way. The English-above-German
    rule finds nothing above the German run and used to raise "No English paragraphs
    extracted", losing two fully translated lectures from the volume.
    """

    fixtures = {
        "german_first": (
            '<html><body><div class="contentBegins"><div class="articleBox">'
            '<p>%s</p>'
            '<p>%s</p>'
            '<p>%s</p>'
            '<p>%s</p>'
            '</div></div></body></html>' % (DE1, DE2, EN1, EN2)
        ),
        "english_first": (
            '<html><body><div class="contentBegins"><div class="articleBox">'
            '<p>%s</p>'
            '<p>%s</p>'
            '<p>%s</p>'
            '<p>%s</p>'
            '</div></div></body></html>' % (EN1, EN2, DE1, DE2)
        ),
    }

    def test_translation_below_the_german_is_found(self):
        blocks, _fn = self.extract("german_first")
        text = " ".join(r.text for b in blocks for r in b.runs)
        self.assertIn("If we now look back", text)
        self.assertIn("What, then, is the force", text)

    def test_the_german_original_is_still_excluded(self):
        blocks, _fn = self.extract("german_first")
        text = " ".join(r.text for b in blocks for r in b.runs)
        self.assertNotIn("Wenn wir nunmehr", text)
        self.assertNotIn("Welche Kraft", text)

    def test_the_usual_english_first_layout_is_unchanged(self):
        blocks, _fn = self.extract("english_first")
        text = " ".join(r.text for b in blocks for r in b.runs)
        self.assertIn("If we now look back", text)
        self.assertNotIn("Wenn wir nunmehr", text)


class TestFooterSidebarCutoff(ParseTestBase):
    """A single-column page (no div.English) must be bounded by the side-nav /
    sidebar / footer markers so DONATE and the COTS sidebar verse are dropped."""

    fixtures = {
        "single_column": (
            "<html><body>"
            '<div class="lectureNav">Previous | Next</div>'
            "<p>The opening paragraph of a single column lecture page, long enough "
            "to be retained in the extracted body.</p>"
            "<p>A second genuine body paragraph that also exceeds the forty "
            "character threshold quite comfortably.</p>"
            # everything from here on is below the cutoff and must be dropped
            '<div class="COTS-sidebar">'
            "<p>In quiet thought the soul beholds the weaving light, a Calendar of "
            "the Soul verse that must be excluded.</p>"
            "</div>"
            '<div class="footerContact">'
            "<p>DONATE — make a financial contribution to the Steiner Online "
            "Library, PO Box 400.</p>"
            "</div>"
            "</body></html>"
        ),
    }

    def test_body_before_cutoff_retained(self):
        blocks, footnotes = self.extract("single_column")
        self.assertEqual([], footnotes)
        paras = paragraphs(blocks)
        self.assertEqual(2, len(paras), all_text(blocks))
        self.assertTrue(para_text(paras[0]).startswith("The opening paragraph"))
        self.assertIn("second genuine body paragraph", para_text(paras[1]))

    def test_donate_and_cots_dropped(self):
        blocks, _ = self.extract("single_column")
        text = all_text(blocks)
        self.assertNotIn("DONATE", text)
        self.assertNotIn("financial contribution", text)
        self.assertNotIn("Calendar of the Soul", text)


class TestArticleContainer(ParseTestBase):
    """Inside div.contentBegins the page is the lecture's own content (GA 90a).

    The chrome heuristics — drop paragraphs under 40 characters, drop lines matching the
    boilerplate pattern — dropped real text there, and tables, legends and section labels
    were never read. Above the container the old filtering still applies.
    """

    LONG = "A genuine body paragraph that comfortably exceeds the forty character mark."
    fixtures = {
        "article": (
            "<html><body>"
            "<p>Donate books.</p>"                                  # chrome above: dropped
            '<div class="contentBegins"><h3>10. Description of the Rounds</h3>'
            '<p><span class="paragraphMarker">[ 1 ] </span>%s</p>'
            '<p><span class="paragraphMarker">[ 2 ] </span>Here is how it works:</p>'
            "<p>[Gap in the transcript]</p>"
            '<p><span class="paragraphMarker">[ 3 ] </span>A cycle completed is '
            "denoted by © in these notes, a symbol of the speaker.</p>"
            "<blockquote><p>1. The first subrace, the Indian subrace.</p>\n"
            "2. The peoples who were inspired by the Rupa Plane.</p>\n</blockquote>"
            "<figure><img src=\"/x/images/90-08.webp\" alt=\"Diagram 1\">"
            "<figcaption>The Lemurian human<br>The Atlantean human</figcaption></figure>"
            "<h4>From the Q&amp;A section</h4>"
            "<table><thead><tr><th>Adi-Buddha</th><th>Adi-Atma</th></tr></thead>"
            "<tbody><tr><td>Rupa Plane<br>Measure</td><td>Love</td></tr></tbody></table>"
            "</div>"
            '<div class="leftNavigation"><h4>Week 32</h4><p>Sidebar.</p></div>'
            "</body></html>" % LONG
        ),
    }

    def blocks(self):
        blocks, _fn = self.extract("article")
        return blocks

    def texts(self):
        return [para_text(b) for b in self.blocks() if b.type == BLOCK_PARAGRAPH]

    def test_short_paragraphs_inside_are_kept(self):
        self.assertIn("[ 2 ] Here is how it works:", self.texts())
        self.assertIn("[Gap in the transcript]", self.texts())

    def test_a_copyright_sign_in_the_text_is_not_boilerplate(self):
        self.assertTrue(any(t.startswith("[ 3 ] A cycle completed") for t in self.texts()))

    def test_a_paragraph_that_lost_its_opening_tag_is_restored(self):
        self.assertIn("2. The peoples who were inspired by the Rupa Plane.", self.texts())

    def test_legend_lines_and_labels_are_italic_paragraphs(self):
        labels = [para_text(b) for b in self.blocks()
                  if b.type == BLOCK_PARAGRAPH and b.runs[0].kind == RUN_ITALIC]
        self.assertEqual(labels, ["The Lemurian human", "The Atlantean human",
                                  "From the Q&A section"])

    def test_a_table_becomes_a_table_block(self):
        tables = [b for b in self.blocks() if b.type == "table"]
        self.assertEqual(len(tables), 1)
        self.assertTrue(tables[0].has_header)
        self.assertEqual(tables[0].rows, [["Adi-Buddha", "Adi-Atma"],
                                          ["Rupa Plane / Measure", "Love"]])

    def test_order_follows_the_page(self):
        kinds = [b.type if b.type != BLOCK_PARAGRAPH else para_text(b)[:6]
                 for b in self.blocks()]
        self.assertEqual(kinds[-5:], ["image", "The Le", "The At", "From t", "table"])

    def test_chrome_outside_the_container_is_still_dropped(self):
        text = all_text(self.blocks())
        self.assertNotIn("Donate books", text)
        self.assertNotIn("Week 32", text)
        self.assertNotIn("Sidebar.", text)


class TestTitleCompletion(unittest.TestCase):
    """GA 221's index cuts one title off mid-word; the page's heading finishes it."""

    def page(self, heading):
        return ('<html><body><h1>The Rudolf Steiner Archive</h1><div class="contentBegins">'
                "<h3>%s</h3><p>[ 1 ] Text of the lecture, long enough to count.</p></div>"
                "</body></html>" % heading)

    def title(self, index_title, heading):
        from rsarchive.parse import _complete_title
        return _complete_title(index_title, self.page(heading))

    def test_a_word_cut_off_is_completed(self):
        self.assertEqual(self.title("The Night Person and the Day Perso",
                                    "3. The Night Person and the Day Person. In Pure Thought"),
                         "The Night Person and the Day Person")

    def test_a_whole_title_keeps_its_wording(self):
        for index_title, heading in (
                ("The Night Person and the Day Person", "2. The Night Person and the Day Person. Can"),
                ("Moral Motivations", "7. Moral Impulses"),
                ("First Lecture", "First Lecture"),
                ("Lecture IV", "Lecture IV.")):
            self.assertEqual(self.title(index_title, heading), index_title)


class TestPageTheme(TestTitleCompletion):
    """GA 210's index names each lecture by number; the page heading gives its theme."""

    def theme(self, index_title, heading):
        from rsarchive.parse import _page_theme
        return _page_theme(index_title, self.page(heading))

    def test_a_numbered_lecture_takes_the_page_heading(self):
        self.assertEqual(self.theme("First Lecture", "1. New Year&#8217;s Reflection"),
                         "New Year\u2019s Reflection")
        self.assertEqual(self.theme("Lecture I", "Lecture I: The Mission of Folk Souls"),
                         "The Mission of Folk Souls")

    def test_no_theme_from_a_bare_number_or_a_named_index_title(self):
        for index_title, heading in (("First Lecture", "First Lecture"),
                                     ("Lecture IV", "Lecture IV."),
                                     ("Fourth Lecture", "4. Fourth Lecture"),
                                     ("The Night Person and the Day Perso",
                                      "3. The Night Person and the Day Person. In Pure Thought")):
            self.assertEqual(self.theme(index_title, heading), "", heading)


class TestUnclosedParagraphs(ParseTestBase):
    """GA 212's SOL pages leave some paragraphs unclosed, or close them with a mangled
    "p>", and type one marker as "[ 42]". Each paragraph must stay its own block."""

    fixtures = {
        "page": (
            '<html><body><p>Unclosed chrome above the article, long enough to be kept.'
            '<p>More chrome that is long enough to pass the forty character rule.</p>'
            '<div class="contentBegins"><h3>First Lecture</h3>'
            '<p><span class="paragraphMarker">[ 12 ] </span>The dullness of the will!\n\n'
            '<p><span class="paragraphMarker">[ 13 ] </span>Thus our soul life.</p>\n'
            '<p><span class="paragraphMarker">[ 33 ] </span>Described very precisely.p>\n\n'
            '<p><span class="paragraphMarker">[ 34 ] </span>Let us suppose.</p>\n'
            '<p><span class="paragraphMarker">[ 42] </span>This is something.</p>\n'
            '<p>Two dogs, 2 > 1, and a pup.</p>'
            '<p><span class="paragraphMarker">[ 50 ] </span>Runs into a div'
            '</div><div class="other"><p>Next.</p></div>'
            "</body></html>"
        ),
    }

    def texts(self):
        blocks, _fn = self.extract("page")
        return [para_text(b) for b in blocks if b.type == BLOCK_PARAGRAPH]

    def test_an_unclosed_paragraph_ends_at_the_next_one(self):
        texts = self.texts()
        self.assertIn("[ 12 ] The dullness of the will!", texts)
        self.assertIn("[ 13 ] Thus our soul life.", texts)

    def test_a_mangled_closer_is_dropped(self):
        texts = self.texts()
        self.assertIn("[ 33 ] Described very precisely.", texts)
        self.assertIn("[ 34 ] Let us suppose.", texts)

    def test_a_marker_missing_a_space_is_normalized(self):
        self.assertIn("[ 42 ] This is something.", self.texts())

    def test_closed_paragraphs_and_text_with_gt_are_untouched(self):
        self.assertIn("Two dogs, 2 > 1, and a pup.", self.texts())

    def test_outside_the_container_and_across_block_tags_nothing_changes(self):
        texts = self.texts()
        self.assertTrue(any(t.startswith("Unclosed chrome above the article") and "More chrome" in t
                            for t in texts), texts)
        self.assertTrue(any(t.startswith("[ 50 ] Runs into a div") and "Next." in t
                            for t in texts), texts)


# ---------------------------------------------------------------- one footnote

class TestFootnoteExtraction(ParseTestBase):
    """<sup class="footnote">N<span class="footnoteText">…</span></sup> becomes a
    footnote-ref run in the paragraph plus a footnote definition with LOCAL id."""

    fixtures = {
        "footnote": (
            "<html><body>"
            '<div class="English">'
            "<p>This paragraph carries a reference"
            '<sup class="footnote">1<span class="footnoteText">'
            "Goethe, <i>Faust</i>, part one.</span></sup>"
            " embedded in a sentence that is well over forty characters long.</p>"
            "</div>"
            "</body></html>"
        ),
    }

    def test_footnote_ref_and_definition(self):
        blocks, footnotes = self.extract("footnote")
        paras = paragraphs(blocks)
        self.assertEqual(1, len(paras))

        fn_runs = [r for r in paras[0].runs if r.kind == RUN_FOOTNOTE]
        self.assertEqual(1, len(fn_runs), "exactly one footnote reference expected")

        # LOCAL, per-lecture, 1-based id in body order
        self.assertEqual(1, len(footnotes))
        self.assertEqual(1, footnotes[0].id)
        self.assertEqual(footnotes[0].id, fn_runs[0].footnote_ref)

    def test_footnote_reference_carries_no_text(self):
        blocks, _ = self.extract("footnote")
        fn_run = next(r for r in paragraphs(blocks)[0].runs if r.kind == RUN_FOOTNOTE)
        self.assertEqual("", fn_run.text)

    def test_footnote_body_preserves_italics(self):
        _, footnotes = self.extract("footnote")
        runs = footnotes[0].runs
        # footnote definitions hold only text/italic runs, never nested refs
        self.assertTrue(all(r.kind in (RUN_TEXT, RUN_ITALIC) for r in runs))
        ital = [r for r in runs if r.kind == RUN_ITALIC]
        self.assertEqual(1, len(ital))
        self.assertEqual("Faust", ital[0].text)
        joined = "".join(r.text for r in runs)
        self.assertIn("Goethe,", joined)
        self.assertIn("part one.", joined)

    def test_surrounding_text_runs_present(self):
        blocks, _ = self.extract("footnote")
        text = para_text(paragraphs(blocks)[0])
        self.assertIn("This paragraph carries a reference", text)
        self.assertIn("embedded in a sentence", text)


# -------------------------------------------------------------- verse handling

class TestVerseExtraction(ParseTestBase):
    """A multi-line <blockquote> (split on <br>) becomes a centered-italic verse
    Block; a single-line blockquote falls through to an ordinary body paragraph."""

    fixtures = {
        "verse": (
            "<html><body>"
            '<div class="English">'
            "<p>An introductory paragraph that is comfortably longer than forty "
            "characters so it is retained above the verse.</p>"
            "<blockquote><p>In the beginning was the Word<br>"
            "And the Word was with the light<br>"
            "And the light shone into the darkness</p></blockquote>"
            "<blockquote><p>A single solitary blockquote line that is itself well "
            "over the forty character body threshold.</p></blockquote>"
            "</div>"
            "</body></html>"
        ),
    }

    def test_multiline_blockquote_is_verse(self):
        blocks, _ = self.extract("verse")
        vs = verses(blocks)
        self.assertEqual(1, len(vs), all_text(blocks))
        self.assertEqual(
            [
                "In the beginning was the Word",
                "And the Word was with the light",
                "And the light shone into the darkness",
            ],
            vs[0].lines,
        )

    def test_a_footnote_in_a_verse_stays_a_footnote(self):
        # GA 96, 17 December 1906: the note naming the poem is not its last line.
        path = os.path.join(self._tmp.name, "fn-verse.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write('<html><body><div class="English">'
                    "<p>An introductory paragraph that is comfortably longer than forty "
                    "characters, before the verse.</p>"
                    "<blockquote><p>you are but a troubled guest<br>\n"
                    'in the darkness of this earth.<sup class="footnote">89<span '
                    'class="footnoteText">In \u2018Selige Sehnsucht\u2019, '
                    "<em>Westöstlicher Diwan.</em></span></sup></p></blockquote>"
                    "</div></body></html>")
        with open(path, encoding="utf-8") as f:
            blocks, footnotes = extract_body(f.read())
        vs = verses(blocks)
        self.assertEqual(1, len(vs))
        self.assertEqual(["you are but a troubled guest", "in the darkness of this earth."],
                         vs[0].lines)
        self.assertEqual([r.kind for r in vs[0].runs],
                         [RUN_TEXT, "break", RUN_TEXT, RUN_FOOTNOTE])
        self.assertEqual(1, len(footnotes))
        self.assertEqual("In \u2018Selige Sehnsucht\u2019, Westöstlicher Diwan.",
                         "".join(r.text for r in footnotes[0].runs))
        # and the runs survive a JSON round trip
        from rsarchive.models import Block
        again = Block.from_json(vs[0].to_json())
        self.assertEqual(vs[0].runs, again.runs)
        self.assertEqual(vs[0].lines, again.lines)

    def test_a_verse_without_its_own_paragraph_tag_is_kept(self):
        # GA 96, 29 January 1906: the earth-spirit verse sits directly in <blockquote>.
        path = os.path.join(self._tmp.name, "bare.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write('<html><body><div class="contentBegins">'
                    "<p>He wrote the following lines for the earth spirit, a paragraph "
                    "long enough to stand.</p>\n<blockquote>\nIn life's floods, in roaring "
                    "activity<br>\nI move up and down,<br>\nGoing hither and thither."
                    '<sup class="footnote">9<span class="footnoteText">Goethe, <em>Faust'
                    "</em>.</span></sup>\n</blockquote>\n"
                    "<p>[ 22 ] And so even the physical human being is part of the earth.</p>"
                    "</div></body></html>")
        with open(path, encoding="utf-8") as f:
            blocks, footnotes = extract_body(f.read())
        self.assertEqual([BLOCK_PARAGRAPH, BLOCK_VERSE, BLOCK_PARAGRAPH],
                         [b.type for b in blocks])
        self.assertEqual(["In life's floods, in roaring activity", "I move up and down,",
                          "Going hither and thither."], blocks[1].lines)
        self.assertEqual(1, len(footnotes))

    def extract_html(self, body):
        path = os.path.join(self._tmp.name, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write('<html><body><div class="contentBegins">' + body + "</div></body></html>")
        with open(path, encoding="utf-8") as f:
            return extract_body(f.read())

    def test_a_numbered_list_in_a_quotation_is_kept(self):
        # GA 121, 7 June 1910: "We can distinguish:" and then the four members.
        blocks, _ = self.extract_html(
            "<p>[ 8 ] Four different members. We can distinguish:</p>\n<blockquote>\n<ol>\n"
            "  <li>the Physical body,</li>\n  <li>the Etheric body,</li>\n</ol>\n</blockquote>\n"
            "<p>[ 9 ] and further, as a fore-shining of the higher members,</p>")
        self.assertEqual(["[ 8 ] Four different members. We can distinguish:",
                          "1. the Physical body,", "2. the Etheric body,",
                          "[ 9 ] and further, as a fore-shining of the higher members,"],
                         [para_text(b) for b in blocks])

    def test_nested_lists_keep_their_numbering_and_footnotes_stay_in_order(self):
        # GA 11's chapter summaries: <ol type="I"> with a numbered list inside item II.
        blocks, footnotes = self.extract_html(
            "<p>[ 16 ] Here is a summary.</p>\n<ol type=\"I\">\n <li>The first planet.</li>\n"
            "<li>Seven sub-stages, in the\n <ol>\n <li>cycle, the spirits of will,</li>\n"
            ' <li>cycle, the spirits of wisdom.<sup class="footnote">1<span class="footnoteText">'
            "A note.</span></sup></li>\n </ol>\n</li>\n<li>The fourth cycle.</li>\n</ol>\n"
            '<ul><li>a bullet</li></ul><p>[ 17 ] After.<sup class="footnote">2<span '
            'class="footnoteText">Later note.</span></sup></p>')
        self.assertEqual(["[ 16 ] Here is a summary.", "I. The first planet.",
                          "II. Seven sub-stages, in the", "1. cycle, the spirits of will,",
                          "2. cycle, the spirits of wisdom.", "III. The fourth cycle.",
                          "• a bullet", "[ 17 ] After."],
                         [para_text(b) for b in blocks])
        self.assertEqual(["A note.", "Later note."],
                         ["".join(r.text for r in f.runs) for f in footnotes])

    def test_page_navigation_lists_stay_out(self):
        blocks, _ = self.extract_html(
            "<p>[ 1 ] The lecture text, long enough to be a paragraph of its own.</p>"
            "<ul><li><a href='x'>˂˂ Previous</a></li><li><a href='/'>Table of Contents</a>"
            "</li><li><a href='y'>Next ˃˃</a></li></ul>")
        self.assertEqual(1, len(blocks))

    def test_a_verse_without_footnotes_has_no_runs(self):
        blocks, _ = self.extract("verse")
        self.assertEqual([], verses(blocks)[0].runs)
        self.assertNotIn("runs", verses(blocks)[0].to_json())

    def test_single_line_blockquote_is_ordinary_paragraph(self):
        blocks, _ = self.extract("verse")
        matches = [b for b in paragraphs(blocks)
                   if "single solitary blockquote line" in para_text(b)]
        self.assertEqual(1, len(matches),
                         "single-line blockquote should be a body paragraph, not a verse")

    def test_intro_paragraph_retained_before_verse(self):
        blocks, _ = self.extract("verse")
        self.assertTrue(blocks, "expected at least the intro paragraph and the verse")
        self.assertEqual(BLOCK_PARAGRAPH, blocks[0].type)
        self.assertTrue(para_text(blocks[0]).startswith("An introductory paragraph"))
        # ordering: verse block appears after its introductory paragraph
        verse_index = next(i for i, b in enumerate(blocks) if b.type == BLOCK_VERSE)
        self.assertGreater(verse_index, 0)


# ---------------------------------------------------- italic_runs (unit-level)

class TestItalicRuns(unittest.TestCase):
    """italic_runs: <i>/<em> -> italic Runs; text collapsed and HTML-unescaped."""

    def test_splits_italic_from_surrounding_text(self):
        runs = italic_runs("plain before <i>emphasised</i> plain after")
        kinds = [r.kind for r in runs]
        self.assertEqual([RUN_TEXT, RUN_ITALIC, RUN_TEXT], kinds)
        self.assertEqual("plain before ", runs[0].text)
        self.assertEqual("emphasised", runs[1].text)
        self.assertEqual(" plain after", runs[2].text)

    def test_literal_star_emphasis_across_html_runs(self):
        runs = italic_runs("See *The <i>Development</i> of Organisms* and *Oratio*.")
        self.assertEqual("See The Development of Organisms and Oratio.", "".join(r.text for r in runs))
        self.assertEqual("The Development of OrganismsOratio", "".join(r.text for r in runs if r.kind == RUN_ITALIC))

    def test_non_emphasis_stars_survive(self):
        for literal in (r"\*literal\*", "2 * 3 * 4", "**strong**", "note*", "* * *"):
            self.assertEqual([(RUN_TEXT, literal)], [(r.kind, r.text) for r in italic_runs(literal)])

    def test_em_treated_as_italic(self):
        runs = italic_runs("<em>Stress</em>")
        self.assertEqual(1, len(runs))
        self.assertEqual(RUN_ITALIC, runs[0].kind)
        self.assertEqual("Stress", runs[0].text)

    def test_whitespace_collapsed_and_entities_unescaped(self):
        runs = italic_runs("Goethe   &amp;\n Schiller")
        self.assertEqual(1, len(runs))
        self.assertEqual(RUN_TEXT, runs[0].kind)
        self.assertEqual("Goethe & Schiller", runs[0].text)

    def test_plain_fragment_is_single_text_run(self):
        runs = italic_runs("no markup here at all")
        self.assertEqual(1, len(runs))
        self.assertEqual(RUN_TEXT, runs[0].kind)
        self.assertEqual("no markup here at all", runs[0].text)


if __name__ == "__main__":
    unittest.main()
