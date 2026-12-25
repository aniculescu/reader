#!/usr/bin/env python3
"""
rsarchive.catalog.register — record a built GA volume in the catalog, without its text.

Every GA volume built into an edition is registered, so the catalog stays the index of
the project's work. :func:`register_volume` records:

* the ``volumes`` row (created when missing; blank title, date range and locations
  filled) and ``volumes.curated = 1``;
* a ``lectures`` row for every lecture the GA index lists, in every translation, with
  its rank within that translation as ``seq_in_volume`` and its translator credit;
* each translation's printed order as a ``ga_volume`` cycle with its members, the
  built translation's cycle marked curated;
* the built lectures' position framing, sketches and blackboard drawings (``tafeln``);
* the cross-references found in the built lectures' text.

Lecture text never goes in. ``body_json``, ``footnotes_json`` and ``summary`` keep
whatever they held, and references are extracted from text held in memory only. Like
every row in ``refs`` and every sketch anchor, they keep a short snippet of
context, not the text.

Existing values win. A row's non-empty title, date, city, edition, cycle or book field
is kept as it is, and only blanks are filled. Registering the same volume twice changes
nothing the second time.
"""

from __future__ import annotations

import dataclasses
import os
import sqlite3
from collections import OrderedDict
from typing import Dict, List, Optional, Sequence

from rsarchive.models import Images, Lecture

__all__ = ["register_volume"]

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

# Scalar columns whose stored value wins over the incoming one (fill blanks only).
_KEPT = (("title_en", "title"), ("date_iso", "date_iso"),
         ("date_display", "date_display"), ("city", "city"),
         ("edition_path", "edition_path"), ("translator", "translator"),
         ("cycle_title", "cycle_title"), ("cycle_url", "cycle_url"),
         ("book_title", "book_title"))


def _short_date(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{int(d)} {_MONTHS[int(m) - 1]} {y}"


def date_range(dates: Sequence[str]) -> str:
    """``"1 Jan – 19 Mar 1922"`` (one year) or ``"30 Dec 1921 – 2 Jan 1922"``."""
    known = sorted(d for d in dates if d and len(d) == 10)
    if not known:
        return ""
    first, last = _short_date(known[0]), _short_date(known[-1])
    if first == last:
        return first
    if known[0][:4] == known[-1][:4]:
        return f"{first.rsplit(' ', 1)[0]} – {last}"
    return f"{first} – {last}"


def _relative(path: str, root: str) -> str:
    """A path under ``root`` as a relative path; anything else outside it as ``""``,
    so no local filesystem path reaches the catalog or the public dump."""
    if not path or not os.path.isabs(path):
        return path or ""
    rel = os.path.relpath(path, root)
    return "" if rel.startswith("..") else rel


def _without_text(lec: Lecture, root: str) -> Lecture:
    """``lec`` with its text, notes and summary dropped and image paths made relative."""
    def images(items):
        return [dataclasses.replace(i, local_path=_relative(i.local_path, root))
                for i in items]
    return dataclasses.replace(
        lec, body=[], footnotes=[], summary="", cross_refs=[],
        images=Images(sketches=images(lec.images.sketches),
                      tafeln=images(lec.images.tafeln)))


def _from_index(row) -> Lecture:
    """A metadata-only :class:`Lecture` from a GA index row (no page fetched)."""
    from rsarchive import fetch, parse

    return Lecture(
        ga=row.ga, url=row.url, edition_path=fetch.edition_path_of(row.url),
        title=row.title, cycle_title=row.cycle_title, cycle_url=row.cycle_url,
        book_title=row.book_title, date_iso=row.date_iso,
        date_display=parse._iso_to_display(row.date_iso), city=row.city,
        translator=getattr(row, "translator", ""))


def _keep_existing(conn: sqlite3.Connection, lec: Lecture) -> Lecture:
    """``lec`` with every non-empty stored scalar of its row put back (blanks filled)."""
    row = conn.execute(
        "SELECT " + ", ".join(c for c, _ in _KEPT) + " FROM lectures WHERE url = ?",
        (lec.url,)).fetchone()
    if row is None:
        return lec
    kept = {attr: row[i] for i, (_, attr) in enumerate(_KEPT) if row[i]}
    return dataclasses.replace(lec, **kept)


def _editions(rows) -> "OrderedDict[str, list]":
    """Index rows grouped by their book link, in index order. A single translation
    (no book link) is its own group, keyed by its URL."""
    groups: "OrderedDict[str, list]" = OrderedDict()
    for row in rows:
        groups.setdefault(row.book_url or row.url, []).append(row)
    return groups


def register_volume(conn: sqlite3.Connection, ga, built: Sequence[Lecture],
                    index_rows: Sequence = (), *, title: str = "",
                    root: Optional[str] = None, refs: bool = True) -> Dict[str, object]:
    """Record GA ``ga`` and the lectures ``built`` from it in the catalog, without text.

    ``index_rows`` are the GA index's :class:`rsarchive.fetch.IndexEntry` rows, every
    translation included (``fetch.resolve_ga``). ``title`` names a volume row that does
    not exist yet. ``root`` is the directory image paths are made relative to (default:
    the current directory). Returns counts for the caller to report.
    """
    from rsarchive import cycles, fetch
    from rsarchive.catalog import mapping
    from rsarchive.catalog.ingest import _normalize_ga

    ga = _normalize_ga(ga)
    root = os.path.abspath(root or os.getcwd())
    rows = list(index_rows)
    before = conn.execute("SELECT COUNT(*) FROM lectures WHERE ga = ?", (ga,)).fetchone()[0]

    # The volume: create it when missing, fill blanks, mark it curated.
    dated = sorted({lec.date_iso for lec in built} | {r.date_iso for r in rows} - {""})
    cities: List[str] = []
    for lec in sorted([*built, *rows], key=lambda x: x.date_iso or "9999"):
        if lec.city and lec.city not in cities:
            cities.append(lec.city)
    conn.execute("INSERT OR IGNORE INTO volumes (ga, title_en) VALUES (?, ?)", (ga, title))
    conn.execute(
        "UPDATE volumes SET "
        "title_en = CASE WHEN title_en = '' THEN ? ELSE title_en END, "
        "date_range = CASE WHEN date_range = '' THEN ? ELSE date_range END, "
        "locations = CASE WHEN locations = '' THEN ? ELSE locations END, "
        "curated = 1, updated_at = datetime('now') WHERE ga = ?",
        (title, date_range(dated), ", ".join(cities), ga))

    # Every lecture of every translation, ranked within its translation.
    groups = _editions(rows)
    for members in groups.values():
        fetch.borrow_cities(rows, members)
    seq: Dict[str, int] = {}
    translator: Dict[str, str] = {}
    for members in groups.values():
        for i, row in enumerate(members, 1):
            seq[row.url] = i
            translator[row.url] = getattr(row, "translator", "")
            lec = dataclasses.replace(_from_index(row), ga=ga)
            mapping.upsert_lecture(conn, _keep_existing(conn, lec), seq_in_volume=i)

    # The built lectures: positions, sketches and boards; never their text.
    ids: Dict[str, int] = {}
    for lec in built:
        lean = dataclasses.replace(_without_text(lec, root), ga=ga)  # "090a" -> "90a"
        if not lean.translator and translator.get(lec.url):
            lean = dataclasses.replace(lean, translator=translator[lec.url])
        primary = lec.positions.primary if lec.positions else None
        n = seq.get(lec.url) or (primary.num if primary is not None else None)
        ids[lec.url] = mapping.upsert_lecture(conn, _keep_existing(conn, lean),
                                              seq_in_volume=n)

    # Each translation's printed order.
    stored_cycles = 0
    base = rows[0].cycle_url if rows else ""
    for key, members in groups.items():
        first = members[0]
        if not base or not fetch.is_volume_edition(first, base):
            continue
        found = []
        for i, row in enumerate(members, 1):
            lid = conn.execute("SELECT id FROM lectures WHERE url = ?",
                               (row.url,)).fetchone()
            found.append(cycles.CycleMember(
                position=i, url=row.url, title=row.title, date_iso=row.date_iso,
                ga=ga, city=row.city, lecture_id=lid[0] if lid else None))
        gas, years = cycles.summarize_members(found)
        cid = cycles.store_cycle(conn, cycles.Cycle(
            url=first.book_url, title=getattr(first, "book_name", "") or first.book_title,
            kind="ga_volume", members=found, ga_numbers=gas, year_range=years))
        if any(r.url in ids for r in members):
            conn.execute("UPDATE cycles SET curated = 1 WHERE id = ?", (cid,))
        stored_cycles += 1

    # Cross-references, from text held in memory only.
    new_refs = 0
    if refs:
        from rsarchive.catalog import refs as _refs
        for lec in built:
            new_refs += _refs.extract_references(
                conn, ids[lec.url], body_text=lec.body_text(), footnotes=lec.footnotes)

    conn.commit()
    after = conn.execute("SELECT COUNT(*) FROM lectures WHERE ga = ?", (ga,)).fetchone()[0]
    tafeln = conn.execute("SELECT COUNT(*) FROM tafeln WHERE ga = ?", (ga,)).fetchone()[0]
    leaked = conn.execute(
        "SELECT COUNT(*) FROM lectures WHERE url IN (%s) AND body_json NOT IN ('', '[]')"
        % ",".join("?" * len(ids)), tuple(ids)).fetchone()[0] if ids else 0
    return {"ga": ga, "lectures": after, "new_lectures": after - before,
            "built": len(ids), "cycles": stored_cycles, "tafeln": tafeln,
            "new_refs": new_refs, "with_text": leaked}
