#!/usr/bin/env python3
"""
rsarchive.parse — HTML -> Lecture body/metadata extraction.

This is the "extract" stage of the toolkit (the ``extract.py`` role in DESIGN.md):
given the raw HTML of one rsarchive lecture page it produces the HTML-free model
objects from :mod:`rsarchive.models` (``Block`` / ``Run`` / ``Footnote`` / ``Lecture``).

The logic is ported faithfully from the two proven sources so their hard-won edge
cases are not lost:

  * ``~/.claude/scripts/add_lecture.py`` — ``italic_runs`` / ``tokenize_runs`` /
    ``extract_content`` / ``is_german`` / the footer-sidebar cutoff / the boilerplate
    filter / the verse rules (multi-line blockquote => centered italic verse,
    single-line blockquote => ordinary body paragraph, <40-char paragraphs dropped —
    the last two only where no ``div.contentBegins`` bounds the article).
  * the old TypeScript scraper's ``lecture.ts`` — the clean ``div.English`` selector idea: when
    the page exposes ``div.English`` / ``div.German`` blocks, use them as a STRUCTURAL
    language boundary (body = between the English open and the German start) and skip the
    per-paragraph German-stopword heuristic; otherwise fall back to "first English block
    above the German original". Bounding at the div.German *start* (rather than scanning
    for the div.English *close*) is deliberate — it does not depend on the English div
    being balanced, and it prevents an English paragraph that merely QUOTES German from
    being mistaken for the German original and truncating the lecture.

Footnotes use LOCAL, per-lecture 1-based ids in body order (see models.py). docxbuild
remaps them to doc-global ids at build time; here we only need to allocate the local
ids while walking the body.

Only fetching/formatting metadata that varies per lecture (edition path, display date)
is derived here; the richer index metadata (book/cycle/city/date_iso) is copied straight
off the ``IndexEntry`` produced by :mod:`rsarchive.fetch`.

stdlib only (re / html) so it imports and tests cleanly without third-party packages;
the English/German columns are located by regex on their ``class`` divs rather than bs4.
"""

from __future__ import annotations

import html
import re
from typing import TYPE_CHECKING, Callable, List, Optional, Tuple

try:  # normal package import
    from rsarchive.models import (
        Block,
        Footnote,
        IMAGE_SKETCH,
        IMAGE_TAFEL,
        Lecture,
        Positions,
        RUN_BREAK,
        RUN_ITALIC,
        Run,
    )
except ImportError:  # allow running/tests from inside the package dir
    from models import (  # type: ignore[no-redef]
        Block,
        Footnote,
        IMAGE_SKETCH,
        IMAGE_TAFEL,
        Lecture,
        Positions,
        RUN_BREAK,
        RUN_ITALIC,
        Run,
    )

if TYPE_CHECKING:  # fetch.py is a sibling module; only needed for typing
    from rsarchive.fetch import IndexEntry


__all__ = [
    "italic_runs",
    "tokenize_runs",
    "extract_body",
    "extract_lecture",
]


# --------------------------------------------------------------------------- constants

# German-detection heuristic (from add_lecture.py): a paragraph is the German original
# if it is reasonably long AND carries several German stopwords.
GERMAN_STOP = re.compile(
    r"\b(und|der|die|das|daß|dass|wenn|nicht|einem|einen|ist|sich|auch)\b", re.I
)

# Hard lower bound of the lecture text: side navigation / sidebar cards / footer.
# NOTE (from add_lecture.py): do NOT include the top "lectureNav" (prev/next links that
# precede the body) — only trailing chrome bounds the body.
FOOTER_PATTERNS = (
    r'class="leftNavigation"',
    r'class="rightNavigation"',
    r'class="sidebarCard"',
    r'class="COTS-sidebar"',
    r'class="footerContact"',
    r'class="footerSearch"',
    r'class="newsletter',
    r'class="copyright"',
    r'id="footer',
)

# Boilerplate lines to drop even when they appear inside the body region.
BOILER = re.compile(
    r"(DONATE|financial contribution|Steiner Online Library|PO Box|"
    r"Stay up to date|This material is made available|rsarchive\.org|"
    r"Terms of Service|Privacy Policy|©)",
    re.I,
)

# <div ... class="… English …"> / <div ... class="… German …"> openers (either quote
# style; the language as a whole class). In a bilingual page the English text is in the
# English div and the German ORIGINAL in a separate German div; those openers give a
# STRUCTURAL language boundary, which is far more robust than guessing per paragraph.
_ENGLISH_OPEN = re.compile(
    r"""<div\b[^>]*\bclass\s*=\s*["'][^"']*\bEnglish\b[^"']*["'][^>]*>""", re.I
)
_GERMAN_OPEN = re.compile(
    r"""<div\b[^>]*\bclass\s*=\s*["'][^"']*\bGerman\b[^"']*["'][^>]*>""", re.I
)

# The site's article container. Everything from its opening to the trailing chrome
# (FOOTER_PATTERNS) is the lecture page's own content, so when it is present it bounds
# the body structurally and the chrome heuristics (the 40-character rule, BOILER) are
# not needed — inside it they only ever dropped lecture text: a numbered "[ 16 ] Here is
# how the process works:", "[Gap in the transcript]", a paragraph using "©" as a symbol.
_CONTENT_OPEN = re.compile(
    r"""<div\b[^>]*\bclass\s*=\s*["'][^"']*\bcontentBegins\b[^"']*["'][^>]*>""", re.I
)

# Text left after a closing </p> with no opening tag of its own (GA 90a, 11 Nov 1904:
# "<p>1. …</p>\n2. …</p>"). It is a paragraph whose <p> was lost; restore the tag so
# the paragraph walk sees it. The text must run to a </p> without crossing a block tag.
_ORPHAN_P = re.compile(
    r"(</p>\s*)(?=[^\s<](?:(?!<p\b|</?(?:div|blockquote|table|tr|td|th|li|ul|ol|h\d)\b).)*?</p>)",
    re.I | re.S,
)

# A <p> the source never closed runs into the next one (GA 212, 29 Apr 1922:
# "<p>[ 12 ] … will!\n\n<p>[ 13 ] …</p>"), sometimes behind a mangled closer
# ("… precisely.p>\n\n<p>[ 34 ]"). HTML ends a paragraph at the next <p>, so close it
# there and drop the mangled closer. Content that reaches a block tag first is left as is.
_UNCLOSED_P = re.compile(
    r"(<p\b[^>]*>(?:(?!</p>|<p\b|</?(?:div|blockquote|table|h\d|ul|ol|li)\b).)*?)"
    r"(?:(?<![<\w])/?p>)?(\s*)(?=<p\b)",
    re.I | re.S,
)

# A <blockquote> holding its verse directly, with no <p> (GA 96, 29 Jan 1906: Goethe's
# earth-spirit lines "<blockquote>\nIn life's floods, …<br>\n…</blockquote>"). The
# paragraph walk reads only <p>, so the whole quotation was lost; give it its <p>.
_BARE_BLOCKQUOTE = re.compile(
    r"(<blockquote\b[^>]*>)(\s*)((?:(?!</?(?:blockquote|p|div|table|h\d|ul|ol|li)\b).)*?\S"
    r"(?:(?!</?(?:blockquote|p|div|table|h\d|ul|ol|li)\b).)*?)(\s*)(</blockquote>)",
    re.I | re.S,
)

# MathJax (GA 295's seminars on arithmetic and geometry). Display equations are sometimes
# set between paragraphs with no <p> of their own, which the paragraph walk never reads.
_BARE_EQUATION = re.compile(r"(</p>\s*)(\$\$(?:(?!\$\$|<).)+?\$\$)(?=\s*<)", re.S)
_MATH = re.compile(r"\$\$(.+?)\$\$|\\\((.+?)\\\)", re.S)
_SUPER = str.maketrans("0123456789n", "⁰¹²³⁴⁵⁶⁷⁸⁹ⁿ")
_SUB = str.maketrans("0123456789mn", "₀₁₂₃₄₅₆₇₈₉ₘₙ")


def _tex_to_text(tex: str) -> str:
    """The simple LaTeX the pages use, as the Unicode text a browser's rendering reads."""
    def frac(m):
        top, bottom = (f"({x})" if re.search(r"[\s·+−-]", x.strip()) else x.strip()
                       for x in m.group(1, 2))
        return f"{top}/{bottom}"

    t = tex.strip()
    t = re.sub(r"\\dot\s*\{?(\w)\}?", "\\1\u0307", t)
    for command, char in ((r"\cdot", "·"), (r"\ldots", "…"), (r"\qquad", "\u2003\u2003")):
        t = re.sub(re.escape(command) + r"(?![a-zA-Z])", char, t)
    t = re.sub(r"\\frac\{([^{}]*)\}\{([^{}]*)\}", frac, t)
    t = re.sub(r"\^\{?([0-9n]+)\}?", lambda m: m.group(1).translate(_SUPER), t)
    t = re.sub(r"_\{?([0-9mn]+)\}?", lambda m: m.group(1).translate(_SUB), t)
    return t


def _render_math(html_text: str) -> str:
    html_text = _BARE_EQUATION.sub(r"\1<p>\2</p>", html_text)
    return _MATH.sub(lambda m: _tex_to_text(m.group(1) or m.group(2)), html_text)


# A numbered or bulleted list in the article (GA 121, 7 and 8 June 1910: the members of
# man and the hierarchies; GA 11: each chapter's closing summary, nested, numbered I, II…).
# The paragraph walk reads only <p>, so every list was lost. Before the walk each item
# becomes a paragraph of its own that starts with the number a browser shows for it.
_LIST_TAG = re.compile(r"<(/?)(ol|ul|li)\b([^>]*)>", re.I)
_NAV_ITEM = re.compile(r"^[\W_]*(?:previous|next|table of contents|contents)[\W_]*$", re.I)


def _roman(n: int) -> str:
    out = ""
    for value, digits in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"),
                          (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"),
                          (5, "v"), (4, "iv"), (1, "i")):
        while n >= value:
            out, n = out + digits, n - value
    return out


def _list_marker(kind: str, attrs: str, n: int) -> str:
    """The marker a browser shows for item ``n`` of an <ol type=…> or a <ul>."""
    if kind == "ul":
        return "•"
    t = re.search(r"""\btype\s*=\s*["']?([1aAiI])""", attrs)
    t = t.group(1) if t else "1"
    if t in "iI":
        s = _roman(n)
        return (s.upper() if t == "I" else s) + "."
    if t in "aA":
        s = chr(ord("a") + (n - 1) % 26)
        return (s.upper() if t == "A" else s) + "."
    return f"{n}."


def _lists_to_paragraphs(html_text: str) -> str:
    """Rewrite every <ol>/<ul> as one <p> per item, nested lists after their item's text.

    A list made only of page navigation ("Previous", "Table of Contents", "Next") is
    left as it is, and so stays out of the text as before."""
    out: List[str] = []
    pos = 0
    for m in re.finditer(r"<(ol|ul)\b[^>]*>", html_text, re.I):
        if m.start() < pos:
            continue                                  # inside a list already rewritten
        # find the matching close of this outermost list
        depth, end = 0, None
        for t in _LIST_TAG.finditer(html_text, m.start()):
            if t.group(2).lower() in ("ol", "ul"):
                depth += -1 if t.group(1) else 1
                if depth == 0:
                    end = t.end()
                    break
        if end is None:
            break
        region = html_text[m.start():end]
        items = re.findall(r"<li\b[^>]*>(.*?)(?=<li\b|</li>|<(?:ol|ul)\b|</(?:ol|ul)>)", region, re.S | re.I)
        if items and all(_NAV_ITEM.match(_plain(i) or "x") for i in items if _plain(i)):
            continue
        paras: List[str] = []
        stack: List[Tuple[str, str, int]] = []     # (kind, attrs, items so far)
        text_from = None
        marker = ""

        def flush(upto: int) -> None:
            nonlocal text_from
            if text_from is not None:
                body = re.sub(r"</?p\b[^>]*>", " ", region[text_from:upto]).strip()
                if _plain(body):
                    paras.append(f"<p>{marker} {body}</p>")
                text_from = None

        for t in _LIST_TAG.finditer(region):
            closing, tag, attrs = t.group(1), t.group(2).lower(), t.group(3)
            if tag in ("ol", "ul"):
                flush(t.start())
                if closing:
                    stack.pop()
                else:
                    start = re.search(r"""\bstart\s*=\s*["']?(\d+)""", attrs)
                    stack.append((tag, attrs, int(start.group(1)) - 1 if start else 0))
            elif not closing:                          # <li>
                flush(t.start())
                kind, attrs, n = stack[-1]
                stack[-1] = (kind, attrs, n + 1)
                marker = _list_marker(kind, attrs, n + 1)
                text_from = t.end()
            else:                                      # </li>
                flush(t.start())
        out.append(html_text[pos:m.start()])
        out.append("\n".join(paras))
        pos = end
    out.append(html_text[pos:])
    return "".join(out)


# A paragraph marker typed without one of its spaces ("[ 42] ", GA 212, 7 May 1922).
_MARKER = re.compile(r'(<span class="paragraphMarker">)\s*\[\s*(\d+)\s*\]\s*(</span>)')

# Article content that is not a <p>, kept when the body is bounded by _CONTENT_OPEN:
# section labels (<h4> "From the Q&A section", "Afterword"), diagram legends
# (<figcaption>) and tables.
_LABEL_RE = re.compile(r"<(h4|h5|h6|figcaption)\b[^>]*>(.*?)</\1>", re.I | re.S)
_TABLE_RE = re.compile(r"<table\b.*?</table>", re.I | re.S)
_ROW_RE = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.I | re.S)
_CELL_RE = re.compile(r"<(t[hd])\b[^>]*>(.*?)</\1>", re.I | re.S)
_BR_RE = re.compile(r"<br\s*/?>", re.I)

# Inline illustrations. Match any <img> (png/jpg/webp, any path — not just {ga}-NN.webp)
# and skip site chrome (logos, sidebar, social, Media thumbnails, COTS, etc.).
_IMG_RE = re.compile(r'<img\b[^>]*?src="([^"]+)"[^>]*>', re.I)
_IMG_ALT = re.compile(r'\balt="([^"]*)"', re.I)
# A blackboard drawing: "{ga}-T{NN}.webp", or SOL's "images/Tafel_1.webp" (GA 221).
_TAFEL_SRC = re.compile(r"-T\d+\.|(?:^|/)Tafel[_-]?\d+\.", re.I)
_IMG_CHROME = re.compile(
    r"(logo|banner|button|sidebar|social|newsletter|/Media/|cots|printer|timeline|"
    r"practice|philosophy|karma|christmas|foundstone|savethebooks|facebook|instagram|"
    r"twitter|signup)",
    re.I,
)

_MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)


# ------------------------------------------------------------------------------- runs

# Paired single stars used as emphasis in otherwise ordinary archive HTML.
# Leave escaped stars, strong emphasis, footnote stars and arithmetic alone.
_STAR_EMPHASIS = re.compile(r"(?<![\w*\\])\*(?![\s*])([^*]+?)(?<![\s\\])\*(?![\w*])")


def _star_italics(runs: List[Run]) -> List[Run]:
    text = "".join(run.text for run in runs)
    spans = list(_STAR_EMPHASIS.finditer(text))
    if not spans:
        return runs

    markers = {i for m in spans for i in (m.start(), m.end() - 1)}
    result = []
    offset = 0
    emphasis = False
    for run in runs:
        start = 0
        for i, char in enumerate(run.text):
            if char != "*" or offset + i not in markers:
                continue
            if start < i:
                result.append(Run(kind=RUN_ITALIC if emphasis else run.kind, text=run.text[start:i]))
            emphasis = not emphasis
            start = i + 1
        if start < len(run.text):
            result.append(Run(kind=RUN_ITALIC if emphasis else run.kind, text=run.text[start:]))
        offset += len(run.text)
    return result


def italic_runs(fragment: str) -> List[Run]:
    """Split an HTML fragment into text/italic :class:`Run` objects.

    ``<i>``/``<em>`` spans become ``RUN_ITALIC`` runs; paired single asterisks also mark emphasis. Other text becomes
    ``RUN_TEXT`` runs. Residual tags are stripped, entities are unescaped, and
    whitespace is collapsed to single spaces. Empty runs are dropped. Port of
    ``add_lecture.italic_runs`` (returning model objects instead of tuples).
    """
    raw: List[Tuple[str, str]] = []
    pos = 0
    for m in re.finditer(r"<(?:em|i)\b[^>]*>(.*?)</(?:em|i)>", fragment, re.S):
        pre = fragment[pos:m.start()]
        if pre:
            raw.append(("text", pre))
        raw.append(("ital", m.group(1)))
        pos = m.end()
    tail = fragment[pos:]
    if tail:
        raw.append(("text", tail))

    out: List[Run] = []
    for kind, v in raw:
        v = re.sub(r"<[^>]+>", "", v)              # drop any nested tags
        v = re.sub(r"\s+", " ", html.unescape(v))  # unescape + collapse whitespace
        if v:
            out.append(Run.italic(v) if kind == "ital" else Run.text_run(v))
    return _star_italics(out)


class _FootnoteMarker:
    """Interleaved placeholder for a footnote reference while tokenizing a paragraph."""

    __slots__ = ("content",)

    def __init__(self, content: List[Run]) -> None:
        self.content = content


_FOOTNOTE_RE = re.compile(
    r'<sup class="footnote">(\d+)<span class="footnoteText">(.*?)</span>\s*</sup>', re.S)


def verse_runs(fragment: str, fn_alloc: Callable[[List[Run]], int]) -> List[Run]:
    """Runs for a verse whose lines carry footnote references: each ``<br>``-separated
    line tokenized like a body paragraph, joined by ``RUN_BREAK``. A ``<br>`` inside a
    footnote's own text stays in the footnote. Empty lines are dropped, as in
    ``Block.lines``. (GA 96, 17 December 1906: Goethe's "die and become" verse ends in a
    footnote naming the poem, which would otherwise be printed as the verse's last words.)
    """
    notes: List[str] = []

    def stash(m: "re.Match[str]") -> str:
        notes.append(m.group(0))
        return "\x00%d\x00" % (len(notes) - 1)

    out: List[Run] = []
    for part in re.split(r"<br\s*/?>", _FOOTNOTE_RE.sub(stash, fragment)):
        part = re.sub(r"\x00(\d+)\x00", lambda m: notes[int(m.group(1))], part)
        runs = tokenize_runs(part, fn_alloc)
        if not runs:
            continue
        if out:
            out.append(Run(kind=RUN_BREAK))
        out.extend(runs)
    return out


def tokenize_runs(fragment: str, fn_alloc: Callable[[List[Run]], int]) -> List[Run]:
    """Runs for a single body paragraph, including footnote references.

    Recognises ``<sup class="footnote">N<span class="footnoteText">…</span></sup>``:
    the span's inner runs are handed to ``fn_alloc`` (which registers the footnote and
    returns its LOCAL 1-based id), and a ``RUN_FOOTNOTE`` run carrying that id is emitted
    in its place. ``<br>`` is flattened to a space and the leading/trailing text runs are
    trimmed of outer whitespace. Port of ``add_lecture.tokenize_runs``.
    """
    fragment = re.sub(r"<br\s*/?>", " ", fragment)

    items: List = []  # List[Run | _FootnoteMarker]
    pos = 0
    for m in _FOOTNOTE_RE.finditer(fragment):
        items.extend(italic_runs(fragment[pos:m.start()]))
        items.append(_FootnoteMarker(italic_runs(m.group(2))))
        pos = m.end()
    items.extend(italic_runs(fragment[pos:]))

    # Trim outer whitespace on the leading/trailing text runs (footnotes stay put).
    if items and isinstance(items[0], Run):
        items[0].text = items[0].text.lstrip()
    if items and isinstance(items[-1], Run):
        items[-1].text = items[-1].text.rstrip()

    out: List[Run] = []
    for it in items:
        if isinstance(it, _FootnoteMarker):
            local_id = fn_alloc(it.content)
            out.append(Run.footnote(local_id))
        elif it.text:  # drop runs emptied by the trim above
            out.append(it)
    return out


# ------------------------------------------------------------------------- extraction

# A German paragraph is dense in these stopwords; an English paragraph that merely
# QUOTES German (a book title, a journal name, a verse) is not. Measured over real
# rsarchive pages: German paragraphs run ~0.17 stopwords/word (max 0.24), while English
# paragraphs peak at 0.055 even when quoting a German title. 0.08 sits clear of both.
_GERMAN_DENSITY = 0.08


def _plain(fragment: str) -> str:
    """Visible text of an HTML fragment: tags dropped, entities decoded, spaces collapsed."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def _table_block(table_html: str) -> Optional[Block]:
    """A ``<table>`` as a BLOCK_TABLE; a cell's ``<br>`` lines are joined with " / "."""
    rows, header = [], False
    for i, row in enumerate(_ROW_RE.findall(table_html)):
        cells = _CELL_RE.findall(row)
        if i == 0:
            header = any(tag.lower() == "th" for tag, _ in cells)
        rows.append([" / ".join(t for t in (_plain(l) for l in _BR_RE.split(c)) if t)
                     for _tag, c in cells])
    rows = [r for r in rows if any(r)]
    return Block.table(rows, has_header=header) if rows else None


def _is_german(frag: str) -> bool:
    """True when a paragraph looks like German ORIGINAL text, not English quoting German.

    Requires both an absolute count and a density: a long English paragraph citing
    "Die Bedeutung der Psychoanalyse und ..." trips the raw count of 3 but has a
    stopword density an order of magnitude below real German.
    """
    t = html.unescape(re.sub(r"<[^>]+>", "", frag))
    if len(t) <= 60:
        return False
    hits = len(GERMAN_STOP.findall(t))
    if hits < 3:
        return False
    words = len(t.split())
    return bool(words) and (hits / words) >= _GERMAN_DENSITY


def _extract_paragraphs(page: str, fn_alloc: Callable[[List[Run]], int]) -> List[Block]:
    """The proven paragraph walk from ``add_lecture.extract_content``, returning
    ``Block`` objects. Operates on the whole page; the English body is delimited by the
    ``div.English`` / ``div.German`` structure when present (see below)."""
    bq = [(m.start(), m.end()) for m in re.finditer(r"<blockquote.*?</blockquote>", page, re.S)]

    def in_bq(p: int) -> bool:
        return any(a <= p < b for a, b in bq)

    # Bilingual layout: the English text is in a div.English and the German ORIGINAL in a
    # SEPARATE div.German. When either div is present the language boundary is STRUCTURAL,
    # so bound the body at the div.English open (top) and the div.German start (bottom) and
    # DISABLE the per-paragraph German heuristic below — an English paragraph that merely
    # QUOTES German (a German book title, verse, or phrase) would otherwise falsely trip it
    # and truncate the lecture. Only fall back to the heuristic when neither div is present.
    english = _ENGLISH_OPEN.search(page)
    german = _GERMAN_OPEN.search(page)
    bilingual = bool(english or german)
    top = english.end() if english else 0  # skip nav/chrome before the English column
    # From the article container on (see _CONTENT_OPEN) the page is its own content and
    # needs no chrome filter. The body still starts at ``top``: lines above the container,
    # such as a "Translated by …" credit, are kept or filtered exactly as before.
    content = _CONTENT_OPEN.search(page)
    structural_from = content.end() if content else len(page) + 1

    tables = [(m.start(), m.end()) for m in _TABLE_RE.finditer(page)]

    # Trailing chrome (side-nav / sidebar / footer) is the lower bound of the body; when a
    # German original follows the English, its opener is the tighter (earlier) bound.
    foot_positions = [
        m.start()
        for pat in FOOTER_PATTERNS
        for m in [re.search(pat, page)]
        if m
    ]
    if german and german.start() > top:
        foot_positions.append(german.start())
    foot_positions = [p for p in foot_positions if p > top]
    cut = min(foot_positions) if foot_positions else len(page)

    p_iter = list(re.finditer(r"<p\b[^>]*>(.*?)</p>", page, re.S))
    if bilingual:
        # The structural div.German boundary (in ``cut``) delimits the body; do NOT run the
        # German-stopword heuristic, which false-positives on English-quoting-German.
        gstart = len(p_iter)
    else:
        # No language divs: first English block above the German original — stop at the
        # first paragraph that looks German by stopword density.
        #
        # Require TWO CONSECUTIVE German paragraphs. A German original is always a long
        # run of them, whereas an isolated hit is English quoting German; cutting on a
        # single hit truncated a 52-paragraph lecture at paragraph 5.
        flags = [_is_german(m.group(1)) and not in_bq(m.start()) for m in p_iter]
        gstart = next(
            (i for i in range(len(flags) - 1) if flags[i] and flags[i + 1]),
            len(p_iter),
        )
    gpos = p_iter[gstart].start() if gstart < len(p_iter) else cut

    # The German original usually FOLLOWS the English, but not always: GA-110's fourth
    # and fifth lectures print the German block first and the translation beneath it.
    # Find where the German run ends so that layout can be read too — same two-in-a-row
    # rule, so an English paragraph quoting German does not look like the end of it.
    if gstart < len(p_iter):
        gend = next(
            (i for i in range(gstart, len(flags) - 1)
             if not flags[i] and not flags[i + 1]),
            len(p_iter),
        )
    else:
        gend = len(p_iter)

    def collect(lo: int, hi: int, limit: int) -> List[Tuple[int, Block]]:
        items: List[Tuple[int, Block]] = []
        for i in range(lo, hi):
            m = p_iter[i]
            if m.start() >= limit:  # reached the footer / sidebar / German original
                break
            if m.start() < top:  # nav/chrome paragraph before the English column
                continue
            inside = m.start() >= structural_from   # within the article container
            if inside and any(a <= m.start() < b for a, b in tables):
                continue  # a table's own paragraphs arrive with its BLOCK_TABLE
            frag = m.group(1)
            plain = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", frag))).strip()
            low = plain.lower()
            if not plain:
                continue
            if not inside and (
                low.startswith("a project of")
                or "steiner online library" in low
                or BOILER.search(plain)
            ):
                continue

            is_verse = False
            if in_bq(m.start()):
                lines = [
                    re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", l))).strip()
                    for l in re.split(r"<br\s*/?>", frag)
                ]
                lines = [l for l in lines if l]
                if len(lines) > 1:  # multi-line blockquote => verse
                    if _FOOTNOTE_RE.search(frag):
                        # Keep the reference; the note's text is not part of the verse.
                        block = Block.verse_with_runs(verse_runs(frag, fn_alloc))
                    else:
                        block = Block.verse(lines)
                    items.append((m.start(), block))
                    is_verse = True

            if not is_verse:  # single-line blockquote or ordinary paragraph => body text
                if len(plain) < 40 and not inside:
                    continue
                runs = tokenize_runs(frag, fn_alloc)
                if runs:
                    items.append((m.start(), Block.paragraph(runs)))

        return items

    body_limit = min(cut, gpos)  # images/paragraphs kept only within the English body
    items = collect(0, gstart, body_limit)
    if not items and gend < len(p_iter):
        # Nothing above the German original — the translation is the block below it.
        body_limit = cut
        top = p_iter[gend].start()
        items = collect(gend, len(p_iter), body_limit)

    # Inline illustrations: interleave <img> in the article by source position. Sketches
    # ({ga}-{NN}) render inline; Tafeln ({ga}-T{NN}) are classified for separate handling.
    for im in _IMG_RE.finditer(page):
        if im.start() < top or im.start() >= body_limit:
            continue
        src = im.group(1)
        if _IMG_CHROME.search(src):
            continue
        am = _IMG_ALT.search(im.group(0))
        kind = IMAGE_TAFEL if _TAFEL_SRC.search(src) else IMAGE_SKETCH
        items.append((im.start(), Block.image(src, am.group(1) if am else "", kind)))

    # Section labels, diagram legends and tables of the article itself. Only read inside
    # the article container, where nothing else (sidebar headings) can reach.
    lo = max(top, structural_from)
    for m in _LABEL_RE.finditer(page):
        if lo <= m.start() < body_limit:
            for line in _BR_RE.split(m.group(2)):   # a legend: one paragraph per line
                text = _plain(line)
                if text:
                    items.append((m.start(), Block.paragraph([Run.italic(text)])))
    for a, b in tables:
        if lo <= a < body_limit:
            block = _table_block(page[a:b])
            if block:
                items.append((a, block))

    items.sort(key=lambda t: t[0])
    return [b for _pos, b in items]


def extract_body(page_html: str) -> Tuple[List[Block], List[Footnote]]:
    """Extract the English body of a lecture page into model objects.

    Use the ``div.English`` / ``div.German`` structure as the language boundary when
    present; otherwise take the first English block above the German original (stopword
    heuristic). Apply the footer/sidebar cutoff; where no ``div.contentBegins`` bounds
    the article, also apply the boilerplate filter and drop paragraphs shorter than 40
    characters (inside it, keep ``<h4>`` labels, ``<figcaption>`` legends and tables
    too). Restore ``<p>`` openers the source lost, close (inside the container) the
    paragraphs it never closed, treat a multi-line ``<blockquote>`` as a verse
    block (and a single-line one as ordinary body), and allocate LOCAL footnote ids in
    body order. Returns ``(blocks, footnotes)``.

    Raises ``ValueError`` if nothing could be extracted.
    """
    page = re.sub(r"<!--.*?-->", "", page_html, flags=re.S)  # drop commented-out German
    content = _CONTENT_OPEN.search(page)
    if content:                                              # close unclosed paragraphs
        rest = _UNCLOSED_P.sub(r"\1</p>\2", page[content.end():])
        rest = _render_math(rest)                                  # MathJax to plain text
        rest = _lists_to_paragraphs(rest)                          # one <p> per list item
        rest = _BARE_BLOCKQUOTE.sub(r"\1\2<p>\3</p>\4\5", rest)   # give a bare verse its <p>
        page = page[:content.end()] + rest
    page = _ORPHAN_P.sub(r"\1<p>", page)                     # restore lost <p> openers
    page = _MARKER.sub(r"\1[ \2 ] \3", page)

    footnotes: List[Footnote] = []

    def fn_alloc(content_runs: List[Run]) -> int:
        fid = len(footnotes) + 1
        footnotes.append(Footnote(id=fid, runs=content_runs))
        return fid

    blocks = _extract_paragraphs(page, fn_alloc)
    if not blocks:
        raise ValueError("No English paragraphs extracted — check page structure.")
    return blocks, footnotes


# --------------------------------------------------------------------------- metadata

def _edition_path_of(url: str) -> str:
    """Translation-path segment between ``/GA{n}/`` and the filename.

    e.g. ``.../Lectures/GA228/English/SOL2024/19230908p01.html`` -> ``English/SOL2024``;
    ``.../GA211/Singles/x.html`` -> ``Singles``; ``.../GA9/x.html`` -> ``""``.
    """
    if not url:
        return ""
    clean = url.split("?", 1)[0].split("#", 1)[0]
    m = re.search(r"/GA\d+[a-z]?/(.*)$", clean)
    if not m:
        return ""
    rest = m.group(1)
    if "/" in rest:
        return rest.rsplit("/", 1)[0].strip("/")
    return ""


def _iso_to_display(iso: str) -> str:
    """"1923-09-08" -> "September 8, 1923" (subtitle line 2). Empty/invalid -> ""."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})$", iso or "")
    if not m:
        return ""
    year, mo, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not (1 <= mo <= 12) or not (1 <= day <= 31):
        return ""
    return f"{_MONTHS[mo - 1]} {day}, {year}"


def _attr(entry: "IndexEntry", name: str) -> str:
    """Read an IndexEntry field with a safe default (duck-typed to avoid a hard
    dependency on fetch.py at import time)."""
    return getattr(entry, name, "") or ""


def _complete_title(title: str, page_html: str) -> str:
    """Finish an index title that was cut off mid-word, using the page's own heading.

    GA 221's index lists "The Night Person and the Day Perso" for a page headed
    "3. The Night Person and the Day Person. In ‘Pure Thought …’". Only the cut-off word
    is completed. The index title stays authoritative, so the heading's subtitle is not
    taken over, and any other mismatch leaves the title as it is.
    """
    content = _CONTENT_OPEN.search(page_html)
    m = re.search(r"<h3\b[^>]*>(.*?)</h3>", page_html[content.end():] if content else "", re.S)
    if not title or not m or not title[-1].isalpha():
        return title
    heading = re.sub(r"^\d+\.\s*", "", _plain(m.group(1)))
    rest = heading[len(title):] if heading.startswith(title) else ""
    word = re.match(r"[^\W\d_]+", rest)
    return title + word.group(0) if word else title


_ORDINAL_TITLE = re.compile(r"(?i)^(?:lecture\s+[\w-]+|[\w-]+\s+lecture)\.?$")


def _page_theme(title: str, page_html: str) -> str:
    """The page heading's own title, when the index names the lecture by number alone.

    GA 210's index lists "First Lecture" … "Fourteenth Lecture" while each SOL page is
    headed "1. New Year's Reflection" and so on: that heading is the lecture's theme,
    printed under the Heading1. A heading that is itself only a number ("First Lecture",
    "Lecture IV.") gives none, and an index title that names the lecture keeps the page
    heading out, as :func:`_complete_title` does (GA 221).
    """
    if not _ORDINAL_TITLE.match(title or ""):
        return ""
    content = _CONTENT_OPEN.search(page_html)
    m = re.search(r"<h3\b[^>]*>(.*?)</h3>", page_html[content.end():] if content else "", re.S)
    if not m:
        return ""
    heading = re.sub(r"^\d+\.\s*", "", _plain(m.group(1))).strip()
    if heading.lower().startswith(title.lower()):          # "Lecture I: The Mission"
        heading = heading[len(title):].lstrip(" .:–—-").strip()
    if not heading or _ORDINAL_TITLE.match(heading) or heading.lower() == title.lower():
        return ""
    return heading


def extract_lecture(entry: "IndexEntry", page_html: str) -> Lecture:
    """Compose a full :class:`Lecture` from an ``IndexEntry`` and the page HTML.

    Copies the authoritative index metadata (url/ga/title/book/cycle/date/city),
    derives ``edition_path`` from the url and ``date_display`` from ``date_iso``, and runs
    :func:`extract_body`. ``positions`` is left at its default (GA_VOLUME with no primary):
    the CLI fills num/count from the user's subtitle-framing flags. ``images`` and
    ``cross_refs`` are likewise attached by callers.
    """
    blocks, footnotes = extract_body(page_html)
    url = _attr(entry, "url")
    date_iso = _attr(entry, "date_iso")
    return Lecture(
        ga=_attr(entry, "ga"),
        url=url,
        edition_path=_edition_path_of(url),
        title=_complete_title(_attr(entry, "title"), page_html),
        cycle_title=_attr(entry, "cycle_title"),
        cycle_url=_attr(entry, "cycle_url"),
        book_title=_attr(entry, "book_title"),
        date_iso=date_iso,
        date_display=_iso_to_display(date_iso),
        city=_attr(entry, "city"),
        translator="",
        positions=Positions(),
        body=blocks,
        footnotes=footnotes,
        thematic_title=_page_theme(_attr(entry, "title"), page_html),
    )
