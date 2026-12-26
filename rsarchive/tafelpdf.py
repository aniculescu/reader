#!/usr/bin/env -S uv run --quiet
# /// script
# requires-python = ">=3.9"
# dependencies = ["Pillow", "reportlab"]
# ///
"""
rsarchive.tafelpdf — a PDF of a volume's blackboard drawings (Tafeln).

Two layouts, one page per board:

``print`` (default, ``tafeln_GA<n>.pdf``)
    The image, upscaled for print and optionally contrast-enhanced, under it "Tafel NN —
    GA n", and the lectures it belongs to, one line per edition that prints it. Every page
    has the image area of the volume's landscape boards; a narrow board is fitted into it,
    centred.

``paperpro`` (``GA-<n>.pdf``)
    A reading edition for the reMarkable Paper Pro in portrait (1620 x 2160 px at 229 ppi),
    set in Philosopher. A cover ("GA-n", the title and subtitle, a black band with
    "Blackboard Drawings"), then per board a two-line header (board, GA, lecture; date,
    place, book), the photograph across the page width, and the board's English key
    below it. Text starts 100 pt from the left edge, clear of the tablet's toolbar. The
    photograph gets the e-paper enhancement (``--enhance epaper``, see ``_enhance_epaper``):
    near-black paper, full-bright chalk, stronger colours, hues unchanged. The font comes
    from the usual font folders or ``--font-dir`` (Philosopher-Regular.ttf,
    Philosopher-Bold.ttf).

A context file (``--context FILE``, JSON) supplies what the sources cannot: the cover lines,
the English key of each board, and, for images that did not come from rsarchive.org, the
image path and lecture of each board. With it, a folder of images is enough::

    {"ga": "229",
     "title": ["Experiencing the", "Course of the Year"],   # cover lines, or one string to wrap
     "subtitle": ["in Four Cosmic", "Imaginations"],
     "edition": "Experiencing the Course of the Year (GA-229)",  # book that heads each page
     "boards": {"1": {"key": [["Wärme", "warmth"],            # German : English, one per line
                              "At right",                       # a subheading
                              ["Salzbildung", "salt formation"]],
                      "note": "In the lecture ... Handwritten date: ...",
                      "enhance": "print",                     # this photo only: print, epaper, none
                      "image": "photos/board1.jpg",          # relative to the context file
                      "lecture": "First Lecture", "date": "1923-10-05",
                      "place": "Dornach", "book": "Experiencing the Course of the Year (GA-229)"},
                "2": "A key as one paragraph"}}

A key given as a list is set as a list under "English key", one "German : English" item
per pair, with the note after it; a key given as a string is one paragraph. Every field is
optional. A board's ``enhance`` overrides ``--enhance`` for that photograph, for one the
automatic profile handles badly (stained or unevenly lit paper). Keys are translation work:
keep context files with the volume's private working data, not in this repository.

For each GA volume the boards come from, in order:
  1. the catalog's ``tafeln`` table, joined to its lecture (title, date, city);
  2. ``rsarchive_tafeln/GA<n>/metadata.json`` (written by ``get-lecture-images.py``), for
     boards, or extra lectures of a board, the catalog lacks;
  3. image files ``<ga>-T<NN>.<ext>`` in that folder that neither lists, without lecture
     data.
Collecting is stdlib and offline. Images are downloaded beforehand with
``rsarchive images --ga N`` or ``get-lecture-images.py``.

OCR is opt-in: ``--ocr`` reads the board's German text locally with Tesseract
(``pytesseract``). ``--translate`` also adds an English column through Google Translate
(``deep-translator``) and is the only step that sends text off the machine.

Building the PDF needs Pillow and reportlab; they are imported only then::

    python3 -m rsarchive.cli tafel-pdf --ga 207 --ga 208
    uv run --with pillow --with reportlab python -m rsarchive.cli tafel-pdf --ga 353 --ocr
    uv run --with pillow --with reportlab python -m rsarchive.cli tafel-pdf --ga 229 \\
        --layout paperpro --context .private/projects/ga229/tafeln-context.json
"""

from __future__ import annotations

import io
import json
import os
import re
import sqlite3
from typing import Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAFEL_DIR = os.path.join(ROOT, "rsarchive_tafeln")
IMAGE_EXTS = ("webp", "jpg", "jpeg", "png")
_TAFEL_FILE = re.compile(r"^(?P<ga>\d+[a-z]?)-T(?P<num>\d{2})\.(?P<ext>%s)$" % "|".join(IMAGE_EXTS), re.I)


def normalize_ga(ga) -> str:
    """'GA 207', '207', 207, '068a' -> '207' / '68a' (no leading zeros)."""
    m = re.search(r"(\d+)([a-z]?)", str(ga).strip(), re.I)
    return (str(int(m.group(1))) + m.group(2).lower()) if m else str(ga).strip()


def ga_dir(ga: str, tafel_dir: str = TAFEL_DIR) -> str:
    """The volume's folder: GA207, or the zero-padded form some downloads used (GA011)."""
    ga = normalize_ga(ga)
    num = re.match(r"\d+", ga).group(0) if re.match(r"\d+", ga) else ga
    for name in ("GA" + ga, "GA" + num.zfill(3) + ga[len(num):]):
        if os.path.isdir(os.path.join(tafel_dir, name)):
            return os.path.join(tafel_dir, name)
    return os.path.join(tafel_dir, "GA" + ga)


def _image_path(folder: str, ga: str, num: int, preferred: Optional[str] = None) -> str:
    exts = ([preferred] if preferred else []) + [e for e in IMAGE_EXTS if e != preferred]
    for stem_ga in {ga, os.path.basename(folder)[2:]}:
        for ext in exts:
            p = os.path.join(folder, "%s-T%02d.%s" % (stem_ga, num, ext))
            if os.path.exists(p):
                return p
    return os.path.join(folder, "%s-T%02d.webp" % (ga, num))


def _add_lecture(entry: Dict, lecture: Dict, source: str) -> None:
    """Add a lecture unless the board already lists it.

    Different sources title the same lecture differently, so a dated lecture an earlier
    source listed is matched by its date; the first source (the catalog) wins. Within one
    source, rows of the same date are kept apart: they are the editions (or the separate
    lectures of one day) that print the board, each with its own book.
    """
    date, title = lecture.get("date", ""), lecture.get("title", "")
    if not (date or title):
        return
    origins = entry.setdefault("_origins", [])
    for known, origin in zip(entry["lectures"], origins):
        same = (date and known.get("date") == date) or (not date and known.get("title") == title)
        if same and (origin != source or known == lecture):
            return
    entry["lectures"].append(lecture)
    origins.append(source)


def collect(gas: List, *, tafel_dir: str = TAFEL_DIR, db_path: Optional[str] = None,
            preferred_format: Optional[str] = None) -> List[Dict]:
    """The boards of ``gas``, sorted by earliest lecture date, then GA and number.

    Each entry: {ga, tafel_number, path, lectures: [{title, date, city, book}], sources}.
    ``db_path`` defaults to the catalog's default; a missing catalog is skipped.
    """
    if db_path is None:
        from rsarchive.catalog import db as _db
        db_path = os.environ.get("RSARCHIVE_CATALOG_DB", _db.DEFAULT_DB_PATH)
    conn = None
    if db_path and os.path.exists(db_path):
        conn = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True)
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'tafeln'").fetchone():
            conn = None

    out: List[Dict] = []
    for raw in gas:
        ga = normalize_ga(raw)
        folder = ga_dir(ga, tafel_dir)
        boards: Dict[int, Dict] = {}

        def board(num: int, source: str) -> Dict:
            e = boards.setdefault(num, {"ga": ga, "tafel_number": num, "lectures": [], "sources": []})
            if source not in e["sources"]:
                e["sources"].append(source)
            return e

        if conn is not None:
            rows = conn.execute(
                "SELECT t.tafel_num, l.title_en, l.date_iso, l.city, l.book_title, l.cycle_title "
                "FROM tafeln t LEFT JOIN lectures l ON l.id = t.lecture_id "
                "WHERE t.ga = ? ORDER BY t.tafel_num", (ga,)).fetchall()
            for num, title, date, city, book, cycle in rows:
                _add_lecture(board(int(num), "catalog"),
                             {"title": title or "", "date": date or "", "city": city or "",
                              "book": book or cycle or ""}, "catalog")
        meta = os.path.join(folder, "metadata.json")
        if os.path.exists(meta):
            with open(meta, encoding="utf-8") as f:
                for item in json.load(f):
                    num = int(item.get("tafel_number") or 0)
                    if not num:
                        continue
                    e = board(num, "metadata.json")
                    lectures = item.get("lectures") or [item]      # old lecture-centric format
                    for lec in lectures:
                        _add_lecture(e, {"title": lec.get("lecture_title", ""), "date": lec.get("date", ""),
                                         "city": lec.get("location", ""), "book": lec.get("book_title", "")},
                                     "metadata.json")
        if os.path.isdir(folder):
            for name in sorted(os.listdir(folder)):
                m = _TAFEL_FILE.match(name)
                if m and normalize_ga(m.group("ga")) == ga:
                    board(int(m.group("num")), "file")
        for e in boards.values():
            e.pop("_origins", None)
            e["path"] = _image_path(folder, ga, e["tafel_number"], preferred_format)
        out.extend(boards.values())

    def key(e):
        dates = [l["date"] for l in e["lectures"] if l.get("date")]
        return (min(dates) if dates else "9999-99-99", e["ga"], e["tafel_number"])
    return sorted(out, key=key)


# ----------------------------------------------------------------- image handling

def _upscale(img, print_width_inches: float, dpi: int):
    from PIL import Image
    target = int(print_width_inches * dpi)
    w, h = img.size
    return img.resize((target, int(h * target / w)), Image.LANCZOS)


def _is_bw(img) -> bool:
    return max(img.convert("HSV").split()[1].tobytes()) <= 10


def _enhance(img):
    from PIL import ImageEnhance, ImageOps
    if _is_bw(img):
        img = ImageOps.autocontrast(img, cutoff=(5, 2))
        img = ImageEnhance.Contrast(img).enhance(1.5)
    else:
        img = ImageEnhance.Contrast(img).enhance(1.3)
        img = ImageEnhance.Color(img).enhance(1.4)
    return ImageEnhance.Sharpness(img).enhance(1.2)


def _percentile(histogram: List[int], q: float) -> int:
    total, acc = sum(histogram), 0
    for value, count in enumerate(histogram):
        acc += count
        if acc >= q * total:
            return value
    return len(histogram) - 1


def _enhance_epaper(img, black: float = 0.75, toe: float = 0.25, colour: float = 1.8):
    """Chalk on dark paper, prepared for e-paper (the Paper Pro's colour E Ink, Kindle
    Colorsoft, or a greyscale reader), which shows far less contrast and saturation than
    a print or a screen.

    The paper goes to a neutral dark grey and the chalk to full brightness. The black
    point sits below the paper (``black`` times its median), so chalk that barely shows
    survives, and a toe (``toe`` of the range) keeps the paper's grain dark. The same black
    point is taken from every channel, less half the paper's tint, so white chalk stays
    white and every hue stays what it is: colours are never moved, only made stronger
    (``colour`` is the exponent of the saturation curve). Saturation is raised on the lit chalk only, most for the palest strokes,
    and coloured strokes are lifted so a blue line still reads against the black. A
    median filter first calms the paper's grain, which the stretch would otherwise turn
    into sparkle; local contrast and sharpening follow.

    An image whose ground is light rather than dark gets the print enhancement."""
    from PIL import Image, ImageChops, ImageFilter
    img = img.convert("RGB")
    paper = _percentile(img.convert("L").histogram(), 0.5)
    if paper > 150:
        return _enhance(img)
    img = img.filter(ImageFilter.MedianFilter(5))
    hist = img.histogram()
    tint = [_percentile(hist[256 * c:256 * (c + 1)], 0.5) for c in range(3)]
    level = sum(tint) / 3
    blacks = [black * (level + 0.5 * (t - level)) for t in tint]
    r, g, b = img.split()
    brightest = _percentile(ImageChops.lighter(r, ImageChops.lighter(g, b)).histogram(), 0.998)
    white = max(max(blacks) + 48, brightest)
    knee = toe * 255                       # below this the curve bends down: grain stays dark
    lut = []
    for b in blacks:
        for i in range(256):
            x = max(0.0, (i - b) / (white - b)) * 255
            lut.append(min(255, round(x * x / knee if x < knee else x)))
    img = img.point(lut)
    paper_v = max(lut[256 * c + tint[c]] for c in range(3))   # the paper, after the curve
    lo = paper_v + 10
    h, s, v = img.convert("HSV").split()
    lit = v.point([0 if x < lo else min(255, (x - lo) * 5) for x in range(256)])
    richer = s.point([min(255, round(255 * (1 - (1 - x / 255) ** colour))) for x in range(256)])
    s = Image.composite(richer, Image.new("L", s.size, 0), lit)      # the paper turns neutral
    lifted = v.point([min(255, round(255 * (x / 255) ** 0.85)) for x in range(256)])
    v = Image.composite(lifted, v, ImageChops.multiply(s, lit))
    img = Image.merge("HSV", (h, s, v)).convert("RGB")
    img = img.filter(ImageFilter.UnsharpMask(radius=max(2, img.size[0] // 100), percent=50, threshold=3))
    return img.filter(ImageFilter.UnsharpMask(radius=2, percent=70, threshold=3))


ENHANCE_PROFILES = ("print", "epaper", "none")


def _process(img, profile: str):
    """Apply an enhancement profile: print, epaper, or none."""
    if profile == "epaper":
        return _enhance_epaper(img)
    if profile == "print":
        return _enhance(img)
    return img


# ------------------------------------------------------------- OCR (opt-in) + translation

def ocr_lines(img, translate: bool = False) -> List[Dict]:
    """German text lines on the board (Tesseract, local). With ``translate``, each line
    also gets an English rendering from Google Translate (sent off the machine)."""
    try:
        import pytesseract
        data = pytesseract.image_to_data(img, lang="deu", output_type=pytesseract.Output.DICT)
    except Exception as e:             # missing pytesseract/tesseract, bad image
        print("    OCR unavailable: %s" % e)
        return []
    words = []
    for i, text in enumerate(data["text"]):
        text = text.strip()
        try:
            conf = int(float(data["conf"][i]))
        except (ValueError, TypeError):
            continue
        if len(text) >= 2 and conf >= 40:
            words.append({"text": text, "conf": conf, "line": (data["block_num"][i], data["line_num"][i])})
    translations: Dict[str, str] = {}
    if translate:
        try:
            from deep_translator import GoogleTranslator
            tr = GoogleTranslator(source="de", target="en")
            for text in {w["text"] for w in words if w["conf"] >= 70}:
                try:
                    translations[text] = tr.translate(text) or ""
                except Exception:
                    translations[text] = ""
        except Exception as e:
            print("    Translation unavailable: %s" % e)
    lines: Dict[tuple, List[Dict]] = {}
    for w in words:
        lines.setdefault(w["line"], []).append(w)
    out = []
    for key in sorted(lines):
        ws = lines[key]
        out.append({"german": " ".join(w["text"] + (" [?]" if w["conf"] < 70 else "") for w in ws),
                    "english": " ".join((translations.get(w["text"], "") if w["conf"] >= 70 else "____")
                                        for w in ws) if translate else ""})
    return out


# ----------------------------------------------------------------------------- PDF

def box_aspect(aspects: List[float]) -> float:
    """Height/width of the image area on every page: the tallest of the boards that are
    no taller than wide (almost all are photographed landscape), else the tallest board.
    A narrow side panel then fits that area instead of stretching every page."""
    wide = [a for a in aspects if a <= 1]
    return max(wide or aspects)


def fit(aspect: float, box_w: float, box_h: float):
    """(width, height) of an image of ``aspect`` scaled to fit the box, full width when
    it can be."""
    if box_w * aspect <= box_h:
        return box_w, box_w * aspect
    return box_h / aspect, box_h


def build_pdf(entries: List[Dict], out_path: str, *, print_width: float = 8.0, dpi: int = 300,
              enhance: bool = True, ocr: bool = False, translate: bool = False,
              profile: str = "print", log=print) -> int:
    """Write the PDF; returns the number of pages. Boards whose image is missing are skipped."""
    try:
        from PIL import Image
        from reportlab.lib.units import inch
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen import canvas
    except ImportError as e:
        raise SystemExit("tafel-pdf needs Pillow and reportlab (%s). Run it with:\n"
                         "  uv run --with pillow --with reportlab python -m rsarchive.cli tafel-pdf ..." % e)
    present = [e for e in entries if os.path.exists(e["path"])]
    for e in entries:
        if e not in present:
            log("  missing image, skipped: %s" % e["path"])
    if not present:
        log("No board images found.")
        return 0
    aspects = []
    for e in present:
        with Image.open(e["path"]) as im:
            aspects.append(im.size[1] / im.size[0])
    margin, img_w = 0.75 * inch, print_width * inch
    box_h = img_w * box_aspect(aspects)
    page_w, page_h = img_w + 2 * margin, box_h + 3.5 * inch + 2 * margin
    c = canvas.Canvas(out_path, pagesize=(page_w, page_h))
    c.setTitle("Rudolf Steiner Tafeln")
    c.setAuthor("rsarchive.org")
    for i, e in enumerate(present, 1):
        log("  [%d/%d] GA %s T%02d" % (i, len(present), e["ga"], e["tafel_number"]))
        img = Image.open(e["path"]).convert("RGB")
        w, h = fit(img.size[1] / img.size[0], img_w, box_h)
        img = _upscale(img, w / inch, dpi)
        if enhance:
            img = _process(img, e.get("enhance") or profile)
        y_img = page_h - margin - h
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=95, dpi=(dpi, dpi))
        buf.seek(0)
        c.drawImage(ImageReader(buf), margin + (img_w - w) / 2, y_img, width=w, height=h)
        y = y_img - 20
        c.setFont("Helvetica-Bold", 14)
        c.drawString(margin, y, "Tafel %02d — GA %s" % (e["tafel_number"], e["ga"]))
        y -= 16
        if e["lectures"]:
            first = e["lectures"][0]
            c.setFont("Helvetica", 10)
            c.drawString(margin, y, "Date: %s     •     Location: %s"
                         % (first.get("date") or "unknown", first.get("city") or "unknown"))
            y -= 16
            c.setFont("Helvetica-Bold", 10)
            c.drawString(margin, y, "Lectures:")
            y -= 14
            c.setFont("Helvetica", 9)
            for lec in e["lectures"]:
                line = "  •  %s" % (lec.get("title") or "unknown")
                if lec.get("book"):
                    line += "   [%s]" % lec["book"]
                c.drawString(margin, y, line)
                y -= 12
        if ocr or translate:
            lines = ocr_lines(img, translate=translate)
            if lines:
                y -= 6
                c.setFont("Helvetica-Bold", 10)
                c.drawString(margin, y, "German text")
                if translate:
                    c.drawString(margin + 280, y, "Translation")
                y -= 2
                c.setStrokeColorRGB(0.6, 0.6, 0.6)
                c.line(margin, y, page_w - margin, y)
                y -= 12
                c.setFont("Helvetica", 9)
                for line in lines:
                    if y < margin:
                        break
                    c.drawString(margin, y, line["german"])
                    if translate:
                        c.drawString(margin + 280, y, line["english"])
                    y -= 12
        c.showPage()
    c.save()
    log("PDF saved: %s (%d pages, %.1f MB)" % (out_path, len(present), os.path.getsize(out_path) / 1048576))
    return len(present)


# ------------------------------------------------------------------ context file

def load_context(path: str) -> Dict:
    """Read a context file (see the module docstring). Board numbers become ints, a bare
    string becomes {"key": ...}, and image paths are made absolute against the file's folder."""
    with open(path, encoding="utf-8") as f:
        ctx = json.load(f)
    if not isinstance(ctx, dict):
        raise ValueError("%s: a context file is a JSON object" % path)
    base = os.path.dirname(os.path.abspath(path))
    boards = {}
    for num, value in (ctx.get("boards") or {}).items():
        board = {"key": value} if isinstance(value, str) else dict(value)
        if isinstance(board.get("key"), list):
            for item in board["key"]:
                if not (isinstance(item, str) or (isinstance(item, list) and len(item) == 2
                                                  and all(isinstance(x, str) for x in item))):
                    raise ValueError("%s: board %s: a key item is a [German, English] pair or a "
                                     "subheading string, not %r" % (path, num, item))
        if board.get("enhance") not in (None,) + ENHANCE_PROFILES:
            raise ValueError("%s: board %s: enhance is one of %s, not %r"
                             % (path, num, ", ".join(ENHANCE_PROFILES), board["enhance"]))
        if board.get("image"):
            board["image"] = os.path.normpath(os.path.join(base, os.path.expanduser(board["image"])))
        boards[int(re.sub(r"\D", "", str(num)) or 0)] = board
    ctx["boards"] = boards
    if ctx.get("ga") is not None:
        ctx["ga"] = normalize_ga(ctx["ga"])
    return ctx


def apply_context(entries: List[Dict], ctx: Dict, ga: Optional[str] = None, log=print) -> List[Dict]:
    """Merge the context's boards into the collected entries.

    A board the sources lack is added when the context gives its image. A context image
    replaces the collected one. A lecture given in the context comes first on its board,
    replacing a collected lecture of the same date. Keys are stored as ``entry["key"]``."""
    ga = normalize_ga(ga or ctx.get("ga") or (entries[0]["ga"] if entries else ""))
    by_num = {e["tafel_number"]: e for e in entries if e["ga"] == ga}
    for num, board in sorted(ctx.get("boards", {}).items()):
        e = by_num.get(num)
        if e is None:
            if not board.get("image"):
                log("  context board %d has no image and the sources do not list it; skipped" % num)
                continue
            e = {"ga": ga, "tafel_number": num, "lectures": [], "sources": []}
            entries.append(e)
            by_num[num] = e
        if "context" not in e["sources"]:
            e["sources"].append("context")
        if board.get("image"):
            e["path"] = board["image"]
        if board.get("key"):
            e["key"] = board["key"]
        if board.get("note"):
            e["note"] = board["note"]
        if board.get("enhance"):
            e["enhance"] = board["enhance"]
        if any(board.get(k) for k in ("lecture", "date", "place", "book")):
            lec = {"title": board.get("lecture", ""), "date": board.get("date", ""),
                   "city": board.get("place", ""), "book": board.get("book", "")}
            if lec["date"]:
                old = [l for l in e["lectures"] if l.get("date") == lec["date"]]
                for k, field in (("title", "title"), ("city", "city"), ("book", "book")):
                    if not lec[k] and old:
                        lec[k] = old[0].get(field, "")
            e["lectures"] = [lec] + [l for l in e["lectures"]
                                     if not (lec["date"] and l.get("date") == lec["date"])]

    def key(e):
        dates = [l["date"] for l in e["lectures"] if l.get("date")]
        return (min(dates) if dates else "9999-99-99", e["ga"], e["tafel_number"])
    return sorted(entries, key=key)


# ------------------------------------------------------------- Paper Pro layout

PAPERPRO_PX = (1620, 2160)            # reMarkable Paper Pro, portrait
PAPERPRO_PPI = 229
PAPERPRO_FONTS = {"Philosopher": "Philosopher-Regular.ttf", "PhilosopherBold": "Philosopher-Bold.ttf"}
FONT_DIRS = ("~/Library/Fonts", "/Library/Fonts", "~/.local/share/fonts", "~/.fonts",
             "/usr/local/share/fonts", "/usr/share/fonts")
# Positions in points from the top-left corner. Text keeps LEFT clear of the tablet's
# toolbar and RIGHT from the other edge.
PP_LEFT, PP_RIGHT = 100.0, 40.0
PP_PHOTO_SIDE, PP_PHOTO_GAP = 6.0, 9.0       # the photo starts 13 pt below the header (48 pt)
PP_KEY_SIZE, PP_KEY_LEADING, PP_BOTTOM = 13.5, 17.0, 24.0
PP_LIST_INDENT = 12.0                 # a key item's text, after its bullet at the margin
PP_COVER_BAND_TOP = 400.0
PP_COVER_TEXT_BOTTOM = 380.0          # lowest baseline of the cover's title and subtitle


def paperpro_page_size():
    return PAPERPRO_PX[0] / PAPERPRO_PPI * 72, PAPERPRO_PX[1] / PAPERPRO_PPI * 72


def find_fonts(font_dir: Optional[str] = None) -> Dict[str, str]:
    """{font name: path} for the Paper Pro layout: from ``font_dir``, then
    $RSARCHIVE_FONT_DIR, then the usual font folders (searched one level deep)."""
    dirs = [d for d in (font_dir, os.environ.get("RSARCHIVE_FONT_DIR")) if d] + list(FONT_DIRS)
    found: Dict[str, str] = {}
    for d in dirs:
        d = os.path.expanduser(d)
        if not os.path.isdir(d):
            continue
        candidates = [d] + [os.path.join(d, s) for s in sorted(os.listdir(d))
                            if os.path.isdir(os.path.join(d, s))]
        for name, filename in PAPERPRO_FONTS.items():
            if name in found:
                continue
            for c in candidates:
                if os.path.isfile(os.path.join(c, filename)):
                    found[name] = os.path.join(c, filename)
                    break
        if len(found) == len(PAPERPRO_FONTS):
            return found
    missing = [f for n, f in PAPERPRO_FONTS.items() if n not in found]
    raise SystemExit("The paperpro layout needs the Philosopher font (%s). Install it, or pass "
                     "--font-dir with the folder that holds it." % ", ".join(missing))


def header_lines(text: str, width: float, measure) -> List[str]:
    """A header as it fits: one line when it can, else broken only at single spaces, so
    the double-spaced "  |  " separators stay whole."""
    if measure(text) <= width:
        return [text]
    lines, current = [], ""
    for part in re.split(r"(?<=\S) (?=\S)", text):
        trial = current + " " + part if current else part
        if measure(trial) <= width or not current:
            current = trial
        else:
            lines.append(current)
            current = part
    lines.append(current)
    for text in lines:
        if measure(text) > width:
            raise ValueError("Too wide for the text area: %r" % text)
    return lines


def wrap_text(text: str, width: float, measure) -> List[str]:
    """Greedy word wrap; ``measure(s)`` is the width of s. A word wider than the line is an error."""
    lines, current = [], ""
    for word in text.split():
        trial = (current + " " + word).strip()
        if measure(trial) <= width:
            current = trial
            continue
        if not current or measure(word) > width:
            raise ValueError("Too wide for the text area: %r" % word)
        lines.append(current)
        current = word
    if current:
        lines.append(current)
    return lines


def _strip_ga(book: str) -> str:
    return re.sub(r"\s*\(GA[- ]?\d+[a-z]?\)\s*$", "", book or "", flags=re.I).strip()


def edition_lecture(e: Dict, edition: Optional[str]) -> Dict:
    """The lecture that heads a board's page: the one from ``edition`` (a book title),
    else the first listed."""
    for lec in e["lectures"]:
        if edition and lec.get("book") == edition:
            return lec
    return e["lectures"][0] if e["lectures"] else {}


def cover_lines(ctx: Dict, entries: List[Dict], measure_title, measure_subtitle, width: float):
    """(title lines, subtitle lines) for the cover: the context's, a string wrapped to
    ``width``; without a title, the book title of the volume wrapped."""
    def lines(value, measure):
        if not value:
            return []
        if isinstance(value, str):
            return wrap_text(value, width, measure)
        return [str(v) for v in value]
    title = ctx.get("title")
    if not title:
        books = [edition_lecture(e, ctx.get("edition")).get("book") for e in entries]
        title = _strip_ga(next((b for b in books if b), ""))
    return lines(title, measure_title), lines(ctx.get("subtitle"), measure_subtitle)


def key_layout(key, note: Optional[str], width: float, measure) -> List[tuple]:
    """The lines of a board's English key as (text, font, indent, bullet).

    A string key is one paragraph after "English key:", the note appended. A list key is
    the heading "English key", then per [German, English] pair the item
    "German : English" behind a bullet, wrapped with a hanging indent, a string item being
    a subheading; the note follows as a paragraph. ``measure(font, text)`` is the width."""
    regular, bold = "Philosopher", "PhilosopherBold"

    def para(text, font=regular, indent=0.0, bullet=False):
        lines = wrap_text(text, width - indent, lambda s: measure(font, s))
        return [(t, font, indent, bullet and i == 0) for i, t in enumerate(lines)]
    if not isinstance(key, list):
        text = " ".join(p for p in (key, note) if p)
        return para("English key: " + text) if text else []
    out = [("English key", bold, 0.0, False)]
    for item in key:
        if isinstance(item, str):
            out += para(item, bold)
        else:
            out += para("%s : %s" % tuple(item), regular, PP_LIST_INDENT, bullet=True)
    return out + (para(note) if note else [])


def build_paperpro(entries: List[Dict], out_path: str, *, ctx: Optional[Dict] = None,
                   font_dir: Optional[str] = None, print_width: float = 8.0, dpi: int = 300,
                   enhance: bool = True, profile: str = "epaper", log=print) -> int:
    """Write the Paper Pro edition (cover + one page per board); returns the number of
    board pages. Boards whose image is missing are skipped."""
    try:
        from PIL import Image
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfgen import canvas
    except ImportError as e:
        raise SystemExit("tafel-pdf needs Pillow and reportlab (%s). Run it with:\n"
                         "  uv run --with pillow --with reportlab python -m rsarchive.cli tafel-pdf ..." % e)
    ctx = ctx or {}
    gas = sorted({e["ga"] for e in entries})
    if len(gas) > 1:
        raise ValueError("The paperpro layout takes one GA volume, not %s" % ", ".join(gas))
    present = [e for e in entries if os.path.exists(e["path"])]
    for e in entries:
        if e not in present:
            log("  missing image, skipped: %s" % e["path"])
    if not present:
        log("No board images found.")
        return 0
    ga = present[0]["ga"]
    fonts = find_fonts(font_dir)
    for name, path in fonts.items():
        pdfmetrics.registerFont(TTFont(name, path))
    W, H = paperpro_page_size()
    text_w = W - PP_LEFT - PP_RIGHT

    def width(text, font, size):
        return pdfmetrics.stringWidth(text, font, size)

    edition = ctx.get("edition")
    title_lines, subtitle_lines = cover_lines(
        ctx, present, lambda s: width(s, "PhilosopherBold", 44), lambda s: width(s, "Philosopher", 27), text_w)
    name = (ctx.get("name") or _strip_ga(edition or "")
            or _strip_ga(edition_lecture(present[0], None).get("book", "")) or " ".join(title_lines))

    c = canvas.Canvas(out_path, pagesize=(W, H))
    c.setTitle("GA-%s: %s - Blackboard Drawings" % (ga, name) if name else "GA-%s - Blackboard Drawings" % ga)
    c.setAuthor(ctx.get("author") or "Rudolf Steiner; English keys prepared for this edition")
    c.setSubject("Paper Pro portrait edition with sidebar-safe Philosopher text")

    def line(text, baseline, font, size, white=False, indent=0.0):
        if indent + width(text, font, size) > text_w:
            raise ValueError("Too wide for the text area (%.0f > %.0f pt): %r"
                             % (indent + width(text, font, size), text_w, text))
        c.setFillColorRGB(*((1, 1, 1) if white else (0, 0, 0)))
        c.setFont(font, size)
        c.drawString(PP_LEFT + indent, H - baseline, text)

    # Cover
    line("GA-%s" % ga, 92, "PhilosopherBold", 62)
    c.setStrokeColorRGB(0, 0, 0)
    c.setLineWidth(2.4)
    c.line(PP_LEFT, H - 116, W - PP_RIGHT, H - 116)
    baseline, last = 178.0, 0.0           # title lines 52 pt apart; subtitle 48 below, 32 apart
    for text in title_lines:
        line(text, baseline, "PhilosopherBold", 44)
        last, baseline = baseline, baseline + 52
    baseline = last + 48 if title_lines else baseline
    for text in subtitle_lines:
        line(text, baseline, "Philosopher", 27)
        last, baseline = baseline, baseline + 32
    if last > PP_COVER_TEXT_BOTTOM:
        raise ValueError("The cover's title and subtitle run into the black band (last line at "
                         "%.0f pt, limit %.0f); use fewer lines" % (last, PP_COVER_TEXT_BOTTOM))
    c.setFillColorRGB(0, 0, 0)
    c.rect(0, 0, W, H - PP_COVER_BAND_TOP, stroke=0, fill=1)
    line("Blackboard", 499, "PhilosopherBold", 57, white=True)
    line("Drawings", 571, "PhilosopherBold", 57, white=True)
    c.bookmarkPage("cover")
    c.addOutlineEntry("Cover", "cover", level=0)
    c.showPage()

    # Boards
    photo_w_max = W - 2 * PP_PHOTO_SIDE
    for i, e in enumerate(present, 1):
        log("  [%d/%d] GA %s T%02d" % (i, len(present), e["ga"], e["tafel_number"]))
        lec = edition_lecture(e, edition)
        lecture = lec.get("title") or ""
        head = "  |  ".join(p for p in ("Tafel %02d" % e["tafel_number"], "GA %s" % ga, lecture) if p)
        meta = "  |  ".join(p for p in (lec.get("date"), lec.get("city"), lec.get("book")) if p)
        # Header: 19 and 35 pt baselines with the photo at 48 pt, as long as each fits one
        # line; a longer lecture or book title wraps and moves the photo down.
        baseline = 19.0
        for i, text in enumerate(header_lines(head, text_w, lambda s: width(s, "PhilosopherBold", 13))):
            baseline += 16 if i else 0
            line(text, baseline, "PhilosopherBold", 13)
        for i, text in enumerate(header_lines(meta, text_w, lambda s: width(s, "Philosopher", 10.5))
                                 if meta else []):
            baseline += 16 if i == 0 else 13.5
            line(text, baseline, "Philosopher", 10.5)
        top = baseline + 13 if meta else baseline + 29

        if not e.get("key"):
            log("    no English key for Tafel %02d" % e["tafel_number"])
        key_lines = key_layout(e.get("key"), e.get("note"), text_w,
                               lambda font, s: width(s, font, PP_KEY_SIZE))
        img = Image.open(e["path"]).convert("RGB")
        aspect = img.size[1] / img.size[0]
        key_h = (PP_PHOTO_GAP + PP_KEY_SIZE + (len(key_lines) - 1) * PP_KEY_LEADING) if key_lines else 0
        photo_w, photo_h = fit(aspect, photo_w_max, H - PP_BOTTOM - key_h - top)
        if photo_w < photo_w_max - 0.01:
            log("    photo reduced to %.0f%% of the page width to fit %s"
                % (100 * photo_w / photo_w_max, "beside its key" if key_lines else "the page"))
        img = _upscale(img, print_width, dpi)
        if enhance:
            img = _process(img, e.get("enhance") or profile)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=95, dpi=(dpi, dpi))
        buf.seek(0)
        x = (W - photo_w) / 2
        c.drawImage(ImageReader(buf), x, H - top - photo_h, width=photo_w, height=photo_h)
        baseline = top + photo_h + PP_PHOTO_GAP + PP_KEY_SIZE
        for text, font, indent, bullet in key_lines:
            if bullet:
                line("\u2022", baseline, "Philosopher", PP_KEY_SIZE)
            line(text, baseline, font, PP_KEY_SIZE, indent=indent)
            baseline += PP_KEY_LEADING
        anchor = "tafel%02d" % e["tafel_number"]
        c.bookmarkPage(anchor)
        c.addOutlineEntry("Tafel %02d - %s" % (e["tafel_number"], lecture) if lecture
                          else "Tafel %02d" % e["tafel_number"], anchor, level=0)
        c.showPage()
    c.save()
    log("PDF saved: %s (cover + %d boards, %.1f MB)" % (out_path, len(present), os.path.getsize(out_path) / 1048576))
    return len(present)


LAYOUTS = ("print", "paperpro")


def default_output(gas: List, tafel_dir: str = TAFEL_DIR, layout: str = "print") -> str:
    if layout == "paperpro":
        return os.path.join(tafel_dir, "GA-%s.pdf" % "_".join(normalize_ga(g) for g in gas))
    return os.path.join(tafel_dir, "tafeln_%s.pdf" % "_".join("GA" + normalize_ga(g) for g in gas))


def run(gas: Optional[List] = None, *, out: Optional[str] = None, tafel_dir: str = TAFEL_DIR,
        db_path: Optional[str] = None, preferred_format: Optional[str] = None, print_width: float = 8.0,
        dpi: int = 300, enhance: bool = True, ocr: bool = False, translate: bool = False,
        layout: str = "print", context: Optional[str] = None, font_dir: Optional[str] = None,
        profile: Optional[str] = None, log=print) -> int:
    """``profile`` is the image enhancement (print, epaper, none); by default print for
    the print layout and epaper for paperpro. ``enhance=False`` means none."""
    if layout not in LAYOUTS:
        raise ValueError("Unknown layout %r; choose from %s" % (layout, ", ".join(LAYOUTS)))
    profile = profile or ("epaper" if layout == "paperpro" else "print")
    if profile not in ENHANCE_PROFILES:
        raise ValueError("Unknown enhancement %r; choose from %s" % (profile, ", ".join(ENHANCE_PROFILES)))
    ctx = load_context(context) if context else {}
    gas = list(gas or [])
    if not gas and ctx.get("ga"):
        gas = [ctx["ga"]]
    if not gas:
        raise SystemExit("Give --ga, or a context file with \"ga\".")
    if ctx.get("ga") and [normalize_ga(g) for g in gas] != [ctx["ga"]]:
        raise SystemExit("The context file is for GA %s, not GA %s"
                         % (ctx["ga"], ", ".join(normalize_ga(g) for g in gas)))
    if layout == "paperpro" and len(gas) != 1:
        raise SystemExit("The paperpro layout takes one GA volume.")
    entries = collect(gas, tafel_dir=tafel_dir, db_path=db_path, preferred_format=preferred_format)
    if ctx:
        entries = apply_context(entries, ctx, gas[0], log=log)
    counts = {}
    for e in entries:
        for s in e["sources"]:
            counts[s] = counts.get(s, 0) + 1
    log("Found %d board(s) for GA %s (%s)." % (len(entries), ", ".join(normalize_ga(g) for g in gas),
                                             ", ".join("%s: %d" % kv for kv in sorted(counts.items())) or "none"))
    out = out or default_output(gas, tafel_dir, layout)
    if layout == "paperpro":
        return build_paperpro(entries, out, ctx=ctx, font_dir=font_dir, print_width=print_width,
                              dpi=dpi, enhance=enhance, profile=profile, log=log)
    if translate:
        log("Translation is on: OCR'd board text is sent to Google Translate.")
    return build_pdf(entries, out, print_width=print_width, dpi=dpi,
                     enhance=enhance, ocr=ocr, translate=translate, profile=profile, log=log)
