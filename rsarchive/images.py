#!/usr/bin/env -S uv run --quiet
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "beautifulsoup4",
# ]
# ///
"""
rsarchive.images — discover + download lecture images (sketches & tafeln).

Ported from ``personal/reader/get-lecture-images.py`` (the GA-index / lecture-page
scan and the size-checked download), returning the shared model objects from
:mod:`rsarchive.models` instead of ad-hoc dicts.

The rsarchive filename convention (see models.py):

    {ga}-{NN}.webp   -> inline SKETCH  (embed into the .docx via illustrations.embed_illustration)
    {ga}-T{NN}.webp  -> blackboard PHOTO / Tafel (save to disk, don't embed; docxbuild
                        emits a ⟦TEMP-TAFEL⟧ note referencing it)

Tafel images live in the German column of a multi-column page. Sketches, when present,
sit inline in the English body.

Downloading uses stdlib :mod:`urllib.request` (no ``requests`` dependency); ``bs4`` is
imported lazily inside :func:`discover_images` so callers that only download (already
have an :class:`~rsarchive.models.Images`) need no HTML parser.

The embedding / temp-note side of images lives in :mod:`rsarchive.illustrations`
(``embed_illustration`` / ``add_tafel_notes``) — this module only finds and fetches.
"""

from __future__ import annotations

import os
import re
import urllib.error
import urllib.request
from typing import Optional
from urllib.parse import urljoin, urlparse

from rsarchive.models import IMAGE_SKETCH, IMAGE_TAFEL, Image, Images

# Skip tiny thumbnails (mirrors get-lecture-images.MIN_IMAGE_SIZE).
MIN_IMAGE_SIZE = 100 * 1024  # 100 KB

_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) rsarchive-toolkit/1.0"
)


def _abs(src: str, page_url: str) -> str:
    if not src:
        return ""
    if src.startswith("http"):
        return src
    return urljoin(page_url, src)


def discover_images(entry, page_html: str) -> Images:
    """Scan a lecture page for sketches ``{ga}-{NN}.webp`` and tafeln ``{ga}-T{NN}.webp``
    (or SOL's ``Tafel_{N}.webp``).

    ``entry`` is any object exposing ``ga`` / ``url`` (an
    :class:`~rsarchive.fetch.IndexEntry` or a :class:`~rsarchive.models.Lecture`). Tafeln
    are collected from the German column when present (mirroring get-lecture-images.py);
    sketches from anywhere on the page. Returns a :class:`~rsarchive.models.Images` with
    ``url`` / ``num`` / ``filename`` filled (``local_path`` is filled later by
    :func:`download_images`). Deduped by ``num`` within each bucket.
    """
    from bs4 import BeautifulSoup  # lazy: keep download path bs4-free

    ga = str(getattr(entry, "ga", "") or "")
    page_url = getattr(entry, "url", "") or ""
    soup = BeautifulSoup(page_html, "html.parser")

    tafel_re = re.compile(rf"(?:^|/){re.escape(ga)}-T(\d{{2}})\.webp$", re.I)
    sketch_re = re.compile(rf"(?:^|/){re.escape(ga)}-(\d{{2}})\.webp$", re.I)
    sol_tafel_re = re.compile(r"/Tafel[_-]?(\d+)(\.(?:webp|png|jpe?g|gif))$", re.I)

    tafeln: dict[int, Image] = {}
    sketches: dict[int, Image] = {}

    german = soup.find("div", class_="German")
    tafel_scope = german if german is not None else soup

    for img in tafel_scope.find_all("img"):
        url = _abs(img.get("src", ""), page_url)
        m = tafel_re.search(url)
        if not m:
            continue
        num = int(m.group(1))
        if num not in tafeln:
            tafeln[num] = Image(kind=IMAGE_TAFEL, num=num, url=url,
                                filename=f"{ga}-T{num:02d}.webp")

    # SOL names some volumes' boards "Tafel_1.webp" (GA 221), numbered across the volume
    # and placed in the English text. Saved as "{ga}-T{NN}", where tafel-pdf finds them.
    for img in soup.find_all("img"):
        url = _abs(img.get("src", ""), page_url)
        m = sol_tafel_re.search(url)
        if m and int(m.group(1)) not in tafeln:
            num = int(m.group(1))
            tafeln[num] = Image(kind=IMAGE_TAFEL, num=num, url=url,
                                filename=f"{ga}-T{num:02d}{m.group(2).lower()}")

    for img in soup.find_all("img"):
        url = _abs(img.get("src", ""), page_url)
        if tafel_re.search(url) or sol_tafel_re.search(url):
            continue  # a tafel, already handled
        m = sketch_re.search(url)
        if not m:
            continue
        num = int(m.group(1))
        if num not in sketches:
            sketches[num] = Image(kind=IMAGE_SKETCH, num=num, url=url,
                                  filename=f"{ga}-{num:02d}.webp")

    return Images(
        sketches=[sketches[n] for n in sorted(sketches)],
        tafeln=[tafeln[n] for n in sorted(tafeln)],
    )


# Steiner e.Lib mirrors rsarchive's illustration tree at the SAME paths under its own
# host. rsarchive has lost some of the files it still links to (every one of GA-110's
# thirteen figures 404s there while the mirror serves them), so a failed fetch is
# retried on the mirror before the illustration is given up on.
MIRROR_BASE = "https://wn.rudolfsteinerelib.org"


def mirror_url(url: str) -> str:
    """The same image path on the Steiner e.Lib mirror, or "" when not applicable."""
    parsed = urlparse(url)
    if not parsed.path or "rudolfsteinerelib.org" in parsed.netloc:
        return ""
    return MIRROR_BASE + parsed.path


def _fetch(url: str, timeout: int) -> Optional[bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except (urllib.error.URLError, urllib.error.HTTPError):
        return None


def volume_url(url: str) -> str:
    """The same file name in the volume's own ``images/`` folder, for a link into an
    edition folder (``/GA161/English/SOL/images/161-04.webp`` ->
    ``/GA161/images/161-04.webp``); "" when the link is already there."""
    m = re.match(r"(.*?/GA\d+[a-z]?/)(.+/)?images/([^/]+)$", url or "", re.I)
    if not m or not m.group(2):
        return ""
    return m.group(1) + "images/" + m.group(3)


def _download_one(url: str, dest: str, overwrite: bool, timeout: int,
                  log=lambda m: None, fallback: str = "") -> Optional[str]:
    if not url:
        return None
    if os.path.exists(dest) and not overwrite:
        return dest
    data = _fetch(url, timeout)
    if data is None:
        alt = mirror_url(url)
        if alt:
            data = _fetch(alt, timeout)
            if data is not None:
                log("    (from the Steiner e.Lib mirror: %s)" % os.path.basename(dest))
    if data is None and fallback:
        data = _fetch(fallback, timeout)
        if data is not None:
            log("    (dead link %s; taken from the volume's images/ folder: %s — check it is "
                "the drawing the page means)" % (url, fallback))
    if data is None:
        return None
    with open(dest, "wb") as fh:
        fh.write(data)
    return dest


def _edition_subdir(url: str) -> str:
    """The folder a sketch lives in below its GA folder, minus ``images`` ("" for the
    GA's own ``images/``).

    One GA can hold two different drawings under one name: GA-183's Second Lecture links
    ``/Lectures/GA183/images/183-01.webp`` while its Ninth links
    ``/Lectures/GA183/English/SOL/images/183-01.webp``. Keyed by bare name, the first
    download stood in for the second.
    """
    m = re.search(r"/GA\d+[a-z]?/(.*)/[^/]+$", urlparse(url).path, re.I)
    if not m:
        return ""
    parts = [p for p in m.group(1).split("/") if p and p.lower() != "images"]
    return os.path.join(*parts) if parts else ""


def download_images(ga: str, out_dir: str, images: Images,
                    overwrite: bool = False, timeout: int = 10,
                    log=lambda m: None) -> Images:
    """Download each image in ``images`` to ``out_dir/GA{ga}/{filename}``.

    Sets ``local_path`` on every image that downloads successfully; skips an existing
    file unless ``overwrite``. Mirrors get-lecture-images.download_image (same GA{ga}
    directory layout). A sketch outside the GA's own ``images/`` folder goes into a
    subfolder named after its edition path (see :func:`_edition_subdir`); tafeln stay
    flat, where ``tafel-pdf`` and the catalog look for them. A file rsarchive no longer
    serves is retried on the Steiner e.Lib mirror (see :func:`mirror_url`). Returns the
    same :class:`~rsarchive.models.Images` (mutated).
    """
    ga_dir = os.path.join(out_dir, f"GA{ga}")
    os.makedirs(ga_dir, exist_ok=True)
    for img in list(images.sketches) + list(images.tafeln):
        filename = img.filename or os.path.basename(urlparse(img.url).path)
        if not filename:
            continue
        folder = ga_dir
        if img.kind == IMAGE_SKETCH and _edition_subdir(img.url):
            folder = os.path.join(ga_dir, _edition_subdir(img.url))
            os.makedirs(folder, exist_ok=True)
        dest = os.path.join(folder, filename)
        # A page can link its sketches relative to its edition folder when the files sit
        # in the volume's images/ (GA 161 Second Lecture, SOL); try there as a last resort.
        fallback = volume_url(img.url) if img.kind == IMAGE_SKETCH else ""
        got = _download_one(img.url, dest, overwrite, timeout, log=log, fallback=fallback)
        if got:
            img.local_path = got
    return images


# ---------------------------------------------------------------------- tafel metadata
#
# ``GA{ga}/metadata.json`` lists a volume's blackboard drawings and every lecture row
# (one per edition) whose page shows each board. ``tafelpdf.collect`` reads it for the
# boards and lectures the catalog lacks. The format is the one the old root script
# ``get-lecture-images.py`` wrote:
#
#     [{"tafel_number": 1, "image_url": "...", "ga": 207, "local_path": "...",
#       "lectures": [{"lecture_title", "book_title", "date", "location"}, ...]}, ...]
#
# Existing files also carry hand-added fields (``evidence``, ``note``,
# ``english_local_path``), so a write merges into the file and never replaces it.

TAFEL_METADATA = "metadata.json"
_APPEARANCE_KEYS = ("lecture_title", "book_title", "date", "location")


def _appearance_key(lecture: dict) -> tuple:
    date = lecture.get("date") or ""
    return (lecture.get("lecture_title") or "", lecture.get("book_title") or "",
            "" if date == "Unknown" else date)


def record_tafeln(boards: dict, ga: str, entry, tafeln) -> dict:
    """Add the lecture row ``entry`` (an :class:`~rsarchive.fetch.IndexEntry`) to each
    board in ``tafeln`` that its page shows. ``boards`` maps tafel number to a
    metadata record and is returned, mutated; a row is listed once per board."""
    appearance = {"lecture_title": getattr(entry, "title", "") or "",
                  "book_title": getattr(entry, "book_title", "") or "",
                  "date": getattr(entry, "date_iso", "") or "",
                  "location": getattr(entry, "city", "") or ""}
    for img in tafeln:
        board = boards.setdefault(img.num, {
            "tafel_number": img.num, "image_url": img.url, "lectures": [],
            "ga": int(ga) if str(ga).isdigit() else str(ga)})
        if img.local_path and not board.get("local_path"):
            board["local_path"] = img.local_path
        if _appearance_key(appearance) not in {_appearance_key(a) for a in board["lectures"]}:
            board["lectures"].append(appearance)
    return boards


def _lectures_of(item: dict) -> list:
    """An existing record's lectures; an old lecture-centric record is its own one."""
    if isinstance(item.get("lectures"), list):
        return item["lectures"]
    own = {k: item[k] for k in _APPEARANCE_KEYS if k in item}
    return [own] if own.get("lecture_title") else []


def write_tafel_metadata(ga: str, out_dir: str, boards: dict) -> Optional[str]:
    """Merge ``boards`` (from :func:`record_tafeln`) into ``out_dir/GA{ga}/metadata.json``.

    Boards and lecture rows already in the file are kept with all their fields; new
    boards are added, new lecture rows appended to their board, and ``image_url`` /
    ``local_path`` filled only where missing. Boards come out in tafel order. Returns
    the path, or ``None`` when there is nothing to write. Raises ``ValueError`` when the
    existing file is not a JSON list, rather than overwrite what it holds.
    """
    if not boards:
        return None
    import json

    path = os.path.join(out_dir, f"GA{ga}", TAFEL_METADATA)
    merged: dict = {}
    extra: list = []                       # records without a usable tafel number
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            existing = json.load(f)
        if not isinstance(existing, list):
            raise ValueError(f"{path}: expected a JSON list of boards")
        for item in existing:
            try:
                num = int(item.get("tafel_number") or 0)
            except (AttributeError, TypeError, ValueError):
                num = 0
            if num and num not in merged:
                merged[num] = item
            else:
                extra.append(item)
    for num, board in boards.items():
        old = merged.get(num)
        if old is None:
            merged[num] = board
            continue
        lectures = _lectures_of(old)
        known = {_appearance_key(a) for a in lectures}
        for a in board["lectures"]:
            if _appearance_key(a) not in known:
                lectures.append(a)
                known.add(_appearance_key(a))
        old["lectures"] = lectures
        for field in ("image_url", "local_path"):
            if board.get(field) and not old.get(field):
                old[field] = board[field]
    text = json.dumps([merged[n] for n in sorted(merged)] + extra, indent=2, ensure_ascii=False)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return path                # unchanged: leave the file (and its mtime) alone
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)
    return path


def convert_sketches_png(images: Images) -> Images:
    """Convert each downloaded sketch webp -> png (via macOS ``sips``) so Word can embed
    it, updating ``local_path`` to the png. No-op for sketches already png or unconverted.

    The png keeps the source's extension in its name (``161-03.webp.png``): a volume can
    serve a different drawing as ``161-03.png`` (GA 161), which a converted
    ``161-03.png`` would shadow in the cache."""
    import subprocess
    for sk in images.sketches:
        p = sk.local_path
        if not p or p.lower().endswith(".png"):
            continue
        png = p + ".png"
        if not os.path.exists(png):
            try:
                subprocess.run(["sips", "-s", "format", "png", p, "--out", png],
                               check=True, capture_output=True)
            except Exception:                                # noqa: BLE001
                continue
        sk.local_path = png
    return images


def body_sketches(lecture):
    """Build the sketch list to embed straight from the body ``BLOCK_IMAGE`` (sketch)
    blocks — the in-text illustrations of the SAME edition as the parsed body, at their
    real positions (``before_prefix`` = text of the next paragraph; for a sketch that
    closes the lecture, ``after_prefix`` = text of the paragraph before it). This avoids
    the edition mismatch between ``discover_images`` (German webp) and the parsed English
    body (edition .gif/.png at correct positions). Returns a list of :class:`Image`."""
    from urllib.parse import urljoin, urlparse
    from rsarchive.models import (BLOCK_IMAGE, BLOCK_PARAGRAPH, IMAGE_SKETCH, Image)
    body = lecture.body
    # A relative src ("images/183-01.webp", GA-183's Ninth Lecture) is relative to the
    # lecture page, not to the site root.
    base = getattr(lecture, "url", "") or "https://rsarchive.org/"

    def text(block) -> str:
        return "".join(r.text for r in block.runs).strip()[:40]

    out, num = [], 0
    for i, b in enumerate(body):
        if b.type != BLOCK_IMAGE or b.img_kind != IMAGE_SKETCH:
            continue
        num += 1
        before = next((text(body[j]) for j in range(i + 1, len(body))
                       if body[j].type == BLOCK_PARAGRAPH and body[j].runs), "")
        after = "" if before else next(
            (text(body[j]) for j in range(i - 1, -1, -1)
             if body[j].type == BLOCK_PARAGRAPH and body[j].runs), "")
        out.append(Image(kind=IMAGE_SKETCH, num=num,
                         url=urljoin(base, b.src),
                         filename=os.path.basename(urlparse(b.src).path),
                         before_prefix=before, after_prefix=after))
    return out


def set_sketch_anchors(lecture) -> None:
    """Populate each sketch's ``before_prefix`` from its position in ``lecture.body``.

    parse.extract_lecture interleaves BLOCK_IMAGE blocks at their source position; the
    embed step (illustrations.embed_lecture_sketches) inserts an image *before* the
    paragraph whose text starts with ``before_prefix``. So anchor each sketch to the text
    of the next real paragraph after its image block."""
    from urllib.parse import urlparse
    from rsarchive.models import BLOCK_IMAGE, BLOCK_PARAGRAPH, IMAGE_SKETCH
    body = lecture.body
    by_file = {}
    for i, b in enumerate(body):
        if b.type == BLOCK_IMAGE and b.img_kind == IMAGE_SKETCH:
            prefix = ""
            for j in range(i + 1, len(body)):
                if body[j].type == BLOCK_PARAGRAPH and body[j].runs:
                    prefix = "".join(r.text for r in body[j].runs).strip()[:40]
                    break
            by_file[os.path.basename(urlparse(b.src).path)] = prefix
    for sk in lecture.images.sketches:
        fname = sk.filename or os.path.basename(urlparse(sk.url).path)
        pref = by_file.get(fname)
        if pref:
            sk.before_prefix = pref


__all__ = [
    "MIN_IMAGE_SIZE",
    "discover_images",
    "download_images",
    "convert_sketches_png",
    "set_sketch_anchors",
]
