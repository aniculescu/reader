"""Private volume metadata: local editions and reviewed subject candidates.

The catalog stores a library key and relative path, never a document's text. The
caller's library configuration resolves the path on the current computer.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import PurePosixPath
from typing import Optional


_FORMATS = {"docx", "epub", "dotx"}
_ROLES = {"complete", "selection", "contents", "working"}
_STATUSES = {"proposed", "approved", "rejected"}


def attach_document(
    conn: sqlite3.Connection,
    ga: str,
    library: str,
    relative_path: str,
    fmt: str,
    role: str,
    sha256: str,
    *,
    status: str = "proposed",
    note: str = "",
) -> bool:
    """Attach an edition to a GA volume; return True only for a new attachment.

    Re-importing the same file is harmless. A changed file hash requires an explicit
    new decision instead of silently changing the record for a reviewed edition.
    """
    if fmt not in _FORMATS or role not in _ROLES or status not in _STATUSES:
        raise ValueError("invalid document format, role, or status")
    p = PurePosixPath(relative_path)
    if not library or not relative_path or p.is_absolute() or ".." in p.parts:
        raise ValueError("document path must be relative to a named library")
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise ValueError("sha256 must be a lowercase hexadecimal digest")
    if conn.execute("SELECT 1 FROM volumes WHERE ga=?", (ga,)).fetchone() is None:
        raise KeyError("unknown GA volume: %s" % ga)
    old = conn.execute(
        "SELECT format, role, sha256, status, note FROM volume_documents "
        "WHERE ga=? AND library=? AND relative_path=?",
        (ga, library, relative_path),
    ).fetchone()
    new = (fmt, role, sha256, status, note)
    if old is not None:
        if tuple(old) != new:
            raise ValueError("document record already exists with different metadata")
        return False
    conn.execute(
        "INSERT INTO volume_documents "
        "(ga,library,relative_path,format,role,sha256,status,note) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (ga, library, relative_path, fmt, role, sha256, status, note),
    )
    return True


def tag_volume(
    conn: sqlite3.Connection,
    ga: str,
    subject_slug: str,
    *,
    approach_note: str,
    evidence: str,
    perspective_slug: Optional[str] = None,
    status: str = "proposed",
) -> bool:
    """Record one volume-level subject judgment without overwriting prior review."""
    if status not in _STATUSES:
        raise ValueError("invalid review status")
    if conn.execute("SELECT 1 FROM volumes WHERE ga=?", (ga,)).fetchone() is None:
        raise KeyError("unknown GA volume: %s" % ga)
    subject = conn.execute("SELECT id FROM subjects WHERE slug=?", (subject_slug,)).fetchone()
    if subject is None:
        raise KeyError("unknown subject: %s" % subject_slug)
    perspective_id = None
    if perspective_slug is not None:
        row = conn.execute("SELECT id FROM perspectives WHERE slug=?", (perspective_slug,)).fetchone()
        if row is None:
            raise KeyError("unknown perspective: %s" % perspective_slug)
        perspective_id = row[0]
    old = conn.execute(
        "SELECT perspective_id, approach_note, evidence, status "
        "FROM volume_subjects WHERE ga=? AND subject_id=?",
        (ga, subject[0]),
    ).fetchone()
    new = (perspective_id, approach_note, evidence, status)
    if old is not None:
        if tuple(old) != new:
            raise ValueError("volume subject already exists with different metadata")
        return False
    conn.execute(
        "INSERT INTO volume_subjects "
        "(ga,subject_id,perspective_id,approach_note,evidence,status) "
        "VALUES (?,?,?,?,?,?)",
        (ga, subject[0], perspective_id, approach_note, evidence, status),
    )
    return True
