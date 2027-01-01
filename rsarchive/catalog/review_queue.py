"""
rsarchive.catalog.review_queue — the catalog's review queues as plain dicts, for the
local review page (``scripts/editorial_review_server.py --catalog``).

Four kinds wait for a decision: ``refs`` (links a lecture makes), ``tags`` (themes of a
lecture), ``documents`` (local editions of a volume) and ``volume_subjects``. Decisions
go through the same functions as the CLI, so a reviewed reference is protected from
later re-extraction exactly as with ``rsarchive catalog refs --approve``. Any decision
can be set back to ``proposed``.

stdlib only.
"""
from __future__ import annotations

import json
import re
import sqlite3
from typing import Any, Dict, List, Optional

from rsarchive.catalog import refs, subjects

KINDS = ("refs", "tags", "documents", "volume_subjects")
STATUSES = ("proposed", "approved", "rejected")
_TABLES = {"refs": "refs", "tags": "lecture_subjects", "documents": "volume_documents",
           "volume_subjects": "volume_subjects"}


def _check(kind: str, status: str) -> None:
    if kind not in KINDS:
        raise ValueError("unknown review kind: %r" % kind)
    if status not in STATUSES:
        raise ValueError("unknown status: %r" % status)


def volume_overview(conn: sqlite3.Connection, ga: str) -> Dict[str, Any]:
    """What volume ``ga`` already carries, every status included: its subjects, and the
    themes of its lectures with the lectures each one tags. The context a reviewer
    needs before approving one more."""
    row = conn.execute("SELECT title_en FROM volumes WHERE ga = ?", (ga,)).fetchone()
    if row is None:
        raise KeyError("no such volume: %s" % ga)
    volume_subjects = [dict(r) for r in conn.execute(
        "SELECT s.name, s.description, x.status, x.approach_note AS note, x.evidence "
        "FROM volume_subjects x JOIN subjects s ON s.id = x.subject_id "
        "WHERE x.ga = ? ORDER BY s.name", (ga,))]
    themes: Dict[str, Dict[str, Any]] = {}
    for r in conn.execute(
            "SELECT s.name, s.description, x.status, l.title_en, l.date_iso "
            "FROM lecture_subjects x JOIN lectures l ON l.id = x.lecture_id "
            "JOIN subjects s ON s.id = x.subject_id WHERE l.ga = ? "
            "ORDER BY s.name, l.date_iso, l.id", (ga,)):
        theme = themes.setdefault(r["name"], {"name": r["name"],
                                              "description": r["description"],
                                              "lectures": []})
        theme["lectures"].append({"title": r["title_en"], "date": r["date_iso"],
                                  "status": r["status"]})
    for s in volume_subjects:
        evidence = s.pop("evidence")
        s["scope"] = book_scope(evidence) if category(ga) == "books" else ""
    return {"ga": ga, "category": category(ga), "title": row["title_en"],
            "subjects": volume_subjects, "themes": list(themes.values())}


# The Complete Edition (GA) numbers its volumes by kind.
CATEGORIES = (("books", 1, 28), ("articles", 29, 46), ("lectures", 51, 354))


def category(ga: str) -> str:
    """``books`` / ``articles`` / ``lectures`` by GA number (a suffix such as the "a" of
    90a does not count), ``other`` for a number outside those ranges."""
    m = re.match(r"\d+", ga)
    n = int(m.group()) if m else 0
    return next((name for name, low, high in CATEGORIES if low <= n <= high), "other")


_CHAPTER = re.compile(r"\bchapters?\s+(?:[IVXLC]+|\d+)\b[^;]*", re.I)


def book_scope(evidence: str) -> str:
    """Which part of a book a subject rests on, read from its evidence line: a numbered
    chapter ("Theosophy, Chapter 1: …"), the part named after the book title ("Title;
    Part" or "Title, essays on …"), or else the whole book. A chapter entered on the
    review page is stored as "Chapter: …"."""
    text = evidence.strip()
    if text.startswith("Chapter: "):
        return text
    m = _CHAPTER.search(text)
    if m:
        return m.group().strip(" .").replace("chapter", "Chapter", 1)
    parts = re.split(r"[;,]\s*", text, maxsplit=1)
    return "Part: %s" % parts[1] if len(parts) == 2 and parts[1] else "Whole book"


def _volume_key(ga: str):
    return (int(re.sub(r"\D", "", ga) or 0), ga)


def by_volume(conn: sqlite3.Connection, status: str = "proposed", *, ga: str = "",
              query: str = "", kind_of: str = "") -> Dict[str, Any]:
    """Subjects and lecture themes of ``status`` (or ``all``) gathered per volume, in GA
    order. Each theme lists the lectures it tags; every entry carries the ``key`` that
    :func:`decide` takes. ``kind_of`` keeps one :func:`category`."""
    volumes: Dict[str, Dict[str, Any]] = {}

    def volume(item):
        return volumes.setdefault(item["ga"], {
            "ga": item["ga"], "category": category(item["ga"]), "title": "",
            "subjects": [], "themes": {}})

    for item in queue(conn, "volume_subjects", status, ga=ga, limit=None)["items"]:
        v = volume(item)
        v["subjects"].append({"name": item["target"], "status": item["status"],
                              "key": item["key"], "note": item["detail"],
                              "scope": item["scope"]})
    for item in queue(conn, "tags", status, ga=ga, limit=None)["items"]:
        v = volume(item)
        v["themes"].setdefault(item["target"], []).append(
            {"title": item["title"], "status": item["status"], "key": item["key"],
             "note": item["detail"]})
    titles = dict(conn.execute("SELECT ga, title_en FROM volumes").fetchall())
    out = []
    want = query.strip().casefold()
    if ga.strip() and not want:             # a volume with nothing yet still gets its card
        try:
            token = _volume_token(conn, ga)
            volume({"ga": token})
        except KeyError:
            pass
    for number in sorted(volumes, key=_volume_key):
        v = volumes[number]
        v["title"] = titles.get(number, "")
        v["themes"] = [{"name": n, "lectures": ls} for n, ls in sorted(v["themes"].items())]
        if kind_of and v["category"] != kind_of:
            continue
        if want and want not in json.dumps(v, ensure_ascii=False).casefold():
            continue
        out.append(v)
    return {"total": len(out), "volumes": out}


def counts(conn: sqlite3.Connection) -> Dict[str, int]:
    """How many entries of each kind are still ``proposed``."""
    return {k: conn.execute("SELECT count(*) FROM %s WHERE status = 'proposed'"
                            % _TABLES[k]).fetchone()[0] for k in KINDS}


def _refs(conn, status: str) -> List[Dict[str, Any]]:
    urls = dict(conn.execute("SELECT id, url FROM lectures").fetchall())
    out = []
    for r in refs.list_refs(conn, status=status):
        target = refs.target_label(r)
        out.append({
            "key": str(r["id"]), "ga": str(r["from_ga"]),
            "title": "%s, %s" % (r["from_title"], r["from_date"] or "n.d."),
            "subtitle": "%s %s · %s · from %s" % (r["kind"], r["relation"], r["origin"], r["source"]),
            "detail": r["cue_text"], "highlight": r["target_hint"], "target": target,
            "needs_target": target == "unresolved", "url": urls.get(r["from_lecture_id"], ""),
        })
    return out


def _tags(conn, status: str) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT ls.lecture_id, ls.subject_id, l.ga, l.date_iso, l.title_en, l.url, s.name, "
        "p.slug AS perspective, ls.approach_note, ls.confidence, ls.evidence "
        "FROM lecture_subjects ls JOIN lectures l ON l.id = ls.lecture_id "
        "JOIN subjects s ON s.id = ls.subject_id "
        "LEFT JOIN perspectives p ON p.id = ls.perspective_id WHERE ls.status = ? "
        "ORDER BY CAST(l.ga AS INTEGER), l.ga, l.date_iso, l.id, s.name", (status,)).fetchall()
    return [{
        "key": "%d:%d" % (r["lecture_id"], r["subject_id"]), "ga": r["ga"],
        "title": "%s, %s" % (r["title_en"], r["date_iso"] or "n.d."),
        "subtitle": " · ".join(x for x in (
            r["perspective"],
            "" if r["confidence"] is None else "confidence %.2f" % r["confidence"]) if x),
        "detail": " — ".join(x for x in (r["approach_note"], r["evidence"]) if x),
        "target": r["name"], "url": r["url"],
    } for r in rows]


def _documents(conn, status: str) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT d.ga, d.library, d.relative_path, d.format, d.role, d.note, v.title_en "
        "FROM volume_documents d JOIN volumes v ON v.ga = d.ga WHERE d.status = ? "
        "ORDER BY CAST(d.ga AS INTEGER), d.ga, d.relative_path", (status,)).fetchall()
    return [{
        "key": json.dumps([r["ga"], r["library"], r["relative_path"]]), "ga": r["ga"],
        "title": r["relative_path"],
        "subtitle": "%s · %s · %s" % (r["library"], r["format"], r["role"]),
        "detail": r["note"], "target": r["title_en"],
    } for r in rows]


def _volume_subjects(conn, status: str) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT x.ga, x.subject_id, x.approach_note, x.evidence, s.name, v.title_en, "
        "p.slug AS perspective FROM volume_subjects x "
        "JOIN volumes v ON v.ga = x.ga JOIN subjects s ON s.id = x.subject_id "
        "LEFT JOIN perspectives p ON p.id = x.perspective_id WHERE x.status = ? "
        "ORDER BY CAST(x.ga AS INTEGER), x.ga, s.name", (status,)).fetchall()
    return [{
        "scope": book_scope(r["evidence"]) if category(r["ga"]) == "books" else "",
        "key": "%s:%d" % (r["ga"], r["subject_id"]), "ga": r["ga"],
        "title": r["title_en"], "subtitle": r["perspective"] or "",
        "detail": " — ".join(x for x in (r["approach_note"], r["evidence"]) if x),
        "target": r["name"],
    } for r in rows]


_ROWS = {"refs": _refs, "tags": _tags, "documents": _documents,
         "volume_subjects": _volume_subjects}


def queue(conn: sqlite3.Connection, kind: str, status: str = "proposed", *, ga: str = "",
          query: str = "", kind_of: str = "", offset: int = 0,
          limit: Optional[int] = 50) -> Dict[str, Any]:
    """One page of a queue: ``{"total": n, "items": [...]}``, each item with its
    ``status``; ``status="all"`` lists every decision together. ``ga`` matches the volume
    exactly (leading zeros ignored); ``query`` is a case-blind substring of any field."""
    wanted = STATUSES if status == "all" else (status,)
    items = []
    for one in wanted:
        _check(kind, one)
        items += [dict(item, status=one) for item in _ROWS[kind](conn, one)]
    if len(wanted) > 1:                     # keep a volume's entries together
        items.sort(key=lambda i: (int(re.sub(r"\D", "", i["ga"]) or 0), i["ga"], i["title"]))
    if ga.strip():
        want = ga.strip().lower().lstrip("0")
        items = [i for i in items if i["ga"].lower().lstrip("0") == want]
    if kind_of:
        items = [i for i in items if category(i["ga"]) == kind_of]
    items = [dict(i, category=category(i["ga"])) for i in items]
    if query.strip():
        want = query.strip().casefold()
        items = [i for i in items
                 if want in " ".join(str(v) for k, v in i.items() if k != "key").casefold()]
    offset = max(0, offset)
    end = None if limit is None else offset + max(1, min(limit, 200))
    return {"total": len(items), "items": items[offset:end]}


def decide(conn: sqlite3.Connection, kind: str, key: str, status: str) -> None:
    """Record ``status`` on one entry. Raises ``ValueError`` (bad input, or approving a
    reference with no target) or ``KeyError`` (no such entry)."""
    _check(kind, status)
    if kind == "refs":
        refs.set_ref_status(conn, int(key), status)
        return
    if kind == "tags":
        lecture_id, subject_id = (int(x) for x in key.split(":"))
        subjects.set_tag_status(conn, lecture_id, subject_id, status)
        return
    if kind == "documents":
        ga, library, path = json.loads(key)
        cur = conn.execute("UPDATE volume_documents SET status = ? "
                           "WHERE ga = ? AND library = ? AND relative_path = ?",
                           (status, ga, library, path))
    else:
        ga, subject_id = key.rsplit(":", 1)
        cur = conn.execute("UPDATE volume_subjects SET status = ? "
                           "WHERE ga = ? AND subject_id = ?", (status, ga, int(subject_id)))
    if cur.rowcount == 0:
        raise KeyError("no such entry: %s" % key)
    conn.commit()


def _volume_token(conn: sqlite3.Connection, ga: str) -> str:
    for token in (ga.strip(), ga.strip().lower().lstrip("0")):
        row = conn.execute("SELECT ga FROM volumes WHERE lower(ga) = lower(?)", (token,)).fetchone()
        if row:
            return row[0]
    raise KeyError("no such volume: %s" % ga)


def choices(conn: sqlite3.Connection, ga: str) -> Dict[str, Any]:
    """What the "add" form of one volume offers: every subject name in the taxonomy and
    the volume's lectures (one row per translation)."""
    ga = _volume_token(conn, ga)
    return {
        "ga": ga,
        "subjects": [r[0] for r in conn.execute("SELECT DISTINCT name FROM subjects ORDER BY name")],
        "lectures": [dict(r) for r in conn.execute(
            "SELECT id, title_en AS title, date_iso AS date, edition_path AS edition "
            "FROM lectures WHERE ga = ? ORDER BY edition_path, date_iso, seq_in_volume, id", (ga,))],
    }


def _subject_id(conn: sqlite3.Connection, name: str) -> int:
    """The subject called ``name`` (any case), created at the top level if new."""
    row = conn.execute("SELECT id FROM subjects WHERE lower(name) = lower(?) ORDER BY id",
                       (name,)).fetchone()
    if row:
        return row[0]
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "subject"
    slug, n = base, 2
    while conn.execute("SELECT 1 FROM subjects WHERE slug = ?", (slug,)).fetchone():
        slug, n = "%s-%d" % (base, n), n + 1
    return subjects.get_or_create_subject(conn, name, slug=slug)


def add(conn: sqlite3.Connection, ga: str, name: str, *,
        lecture_ids: Optional[List[int]] = None, note: str = "",
        chapter: str = "") -> None:
    """Add a subject to volume ``ga``, or, with ``lecture_ids``, a theme to those
    lectures of it. A book takes subjects only, for the whole book or one ``chapter``. An addition made by hand is a decision, so it is ``approved``; one
    that was already proposed or rejected becomes approved and keeps its evidence."""
    ga = _volume_token(conn, ga)
    name, note = " ".join(name.split()), note.strip()
    if not name:
        raise ValueError("give a subject or theme name")
    chapter = " ".join(chapter.split())
    if chapter and category(ga) != "books":
        raise ValueError("only a book takes a chapter")
    if lecture_ids is not None:
        if category(ga) == "books":
            raise ValueError("a book takes subjects, not lecture themes")
        if not lecture_ids:
            raise ValueError("choose at least one lecture")
        mine = {r[0] for r in conn.execute("SELECT id FROM lectures WHERE ga = ?", (ga,))}
        if not set(lecture_ids) <= mine:
            raise ValueError("a chosen lecture is not in GA %s" % ga)
    subject_id = _subject_id(conn, name)
    if lecture_ids is None:
        conn.execute(
            "INSERT INTO volume_subjects (ga, subject_id, approach_note, evidence, status) "
            "VALUES (?, ?, ?, ?, 'approved') ON CONFLICT (ga, subject_id) DO UPDATE SET "
            "status = 'approved', approach_note = CASE WHEN excluded.approach_note = '' "
            "THEN approach_note ELSE excluded.approach_note END, evidence = CASE WHEN "
            "excluded.evidence = '' THEN evidence ELSE excluded.evidence END",
            (ga, subject_id, note, "Chapter: %s" % chapter if chapter else ""))
        conn.commit()
        return
    for lecture_id in lecture_ids:
        subjects.tag_lecture(conn, lecture_id, subject_id, source="manual", approach_note=note)
    conn.commit()


def set_target(conn: sqlite3.Connection, key: str, *, ga: str = "",
               lecture_id: str = "") -> None:
    """Point a reference at a volume or a lecture by hand; this also approves it."""
    refs.retarget_ref(conn, int(key), ga=ga.strip() or None,
                      lecture_id=int(lecture_id) if lecture_id.strip() else None)
