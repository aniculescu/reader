#!/usr/bin/env -S uv run --quiet
# /// script
# requires-python = ">=3.9"
# dependencies = ["Pillow", "reportlab"]
# ///
"""
rsarchive.tafelpdf — a print PDF of a volume's blackboard drawings (Tafeln).

One page per board: the image, upscaled for print and optionally contrast-enhanced, under
it "Tafel NN — GA n", and the lectures it belongs to.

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


def _add_lecture(entry: Dict, lecture: Dict) -> None:
    """Add a lecture unless the board already lists it. Sources title the same lecture
    differently, so a dated lecture is matched by its date; the first source (the catalog)
    wins."""
    date, title = lecture.get("date", ""), lecture.get("title", "")
    if not (date or title):
        return
    for known in entry["lectures"]:
        if (date and known.get("date") == date) or (not date and known.get("title") == title):
            return
    entry["lectures"].append(lecture)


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
                              "book": book or cycle or ""})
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
                                         "city": lec.get("location", ""), "book": lec.get("book_title", "")})
        if os.path.isdir(folder):
            for name in sorted(os.listdir(folder)):
                m = _TAFEL_FILE.match(name)
                if m and normalize_ga(m.group("ga")) == ga:
                    board(int(m.group("num")), "file")
        for e in boards.values():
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

def build_pdf(entries: List[Dict], out_path: str, *, print_width: float = 8.0, dpi: int = 300,
              enhance: bool = True, ocr: bool = False, translate: bool = False,
              log=print) -> int:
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
    aspect = 0.0
    for e in present:
        with Image.open(e["path"]) as im:
            aspect = max(aspect, im.size[1] / im.size[0])
    margin, img_w = 0.75 * inch, print_width * inch
    page_w, page_h = img_w + 2 * margin, img_w * aspect + 3.5 * inch + 2 * margin
    c = canvas.Canvas(out_path, pagesize=(page_w, page_h))
    c.setTitle("Rudolf Steiner Tafeln")
    c.setAuthor("rsarchive.org")
    for i, e in enumerate(present, 1):
        log("  [%d/%d] GA %s T%02d" % (i, len(present), e["ga"], e["tafel_number"]))
        img = Image.open(e["path"]).convert("RGB")
        img = _upscale(img, print_width, dpi)
        if enhance:
            img = _enhance(img)
        h = img.size[1] / img.size[0] * img_w
        y_img = page_h - margin - h
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=95, dpi=(dpi, dpi))
        buf.seek(0)
        c.drawImage(ImageReader(buf), margin, y_img, width=img_w, height=h)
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


def default_output(gas: List, tafel_dir: str = TAFEL_DIR) -> str:
    return os.path.join(tafel_dir, "tafeln_%s.pdf" % "_".join("GA" + normalize_ga(g) for g in gas))


def run(gas: List, *, out: Optional[str] = None, tafel_dir: str = TAFEL_DIR, db_path: Optional[str] = None,
        preferred_format: Optional[str] = None, print_width: float = 8.0, dpi: int = 300,
        enhance: bool = True, ocr: bool = False, translate: bool = False, log=print) -> int:
    entries = collect(gas, tafel_dir=tafel_dir, db_path=db_path, preferred_format=preferred_format)
    counts = {}
    for e in entries:
        for s in e["sources"]:
            counts[s] = counts.get(s, 0) + 1
    log("Found %d board(s) for GA %s (%s)." % (len(entries), ", ".join(normalize_ga(g) for g in gas),
                                             ", ".join("%s: %d" % kv for kv in sorted(counts.items())) or "none"))
    if translate:
        log("Translation is on: OCR'd board text is sent to Google Translate.")
    return build_pdf(entries, out or default_output(gas, tafel_dir), print_width=print_width, dpi=dpi,
                     enhance=enhance, ocr=ocr, translate=translate, log=log)
