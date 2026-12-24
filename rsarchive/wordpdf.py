"""
rsarchive.wordpdf — render a .docx to PDF with Microsoft Word (macOS).

Word is the reference renderer for these editions. LibreOffice renders packages Word
rejects, so only a Word render proves a file opens, and only Word's pagination gives the
page numbers a printed contents page needs (:mod:`rsarchive.contents`).

The owner works in Word alongside these tools, so the render never touches their
documents:

* Word opens a **copy**, under a name made unique for this run, in a dedicated folder.
  The folder stays the same across runs so Word can reuse its file-access grant.
* The copy is found by index, matching both its name and its folder. It is never taken
  from ``active document``. (The installed Word returns ``missing value`` for
  ``full name`` and for documents addressed by name.)
* Only that copy is saved (as PDF) and closed, without saving. Nothing else is
  addressed, and Word is never quit.

The exchange folder and retained PDFs live in ``temp_translations/ReaderProofs``
by default. Pass ``--work-dir`` to use another location. Usage::

    python3 -m rsarchive.cli word-pdf "exports/(GA-090a) ….docx" [--out book.pdf]
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from html import unescape
from pathlib import Path
from typing import Callable
from xml.etree import ElementTree as ET

from rsarchive import docxpackage
from rsarchive.illustrations import CONTENTS_BOOKMARK

WORK_DIR = Path(__file__).resolve().parents[1] / "temp_translations" / "ReaderProofs"
WORD_APP = Path("/Applications/Microsoft Word.app")
WORD_EXCHANGE = "WordExchange"
_W = f"{{{docxpackage.W}}}"
_DOCUMENT = "word/document.xml"
_CONTENTS_PREFIX = CONTENTS_BOOKMARK.split("%", 1)[0]
_CONTENTS_NAME = re.compile(re.escape(_CONTENTS_PREFIX) + r"[0-9]+")
_INTERNAL_LINK = re.compile(
    rb'(<w:hyperlink(?=\s)(?![^>]*\sr:id\s*=)[^>]*?\sw:anchor\s*=\s*")([^"]+)(")'
)

# argv: the copy's POSIX path, the PDF's POSIX path, the copy's file name, and the timeout.
# Values held in variables before comparing: inline `(path of d as text)` inside an `if`
# misparses, and listing documents straight after `open` can fail, hence the retry loop.
_SCRIPT = r'''
on run argv
  set docPath to item 1 of argv
  -- Word's Save As command expects its text path in HFS form.
  set pdfPath to (POSIX file (item 2 of argv)) as text
  set docName to item 3 of argv
  set docLocation to (POSIX file docPath) as text
  set maxAttempts to (item 4 of argv) as integer
  tell application "Microsoft Word"
    set openBefore to count of documents
  end tell
  tell application "Microsoft Word"
    set hit to 0
    repeat with attempt from 1 to maxAttempts
      try
        repeat with i from 1 to (count of documents)
          set n to name of document i
          set p to (path of document i) as text
          if n is docName and (p & ":" & n is docLocation or p & n is docLocation) then set hit to i
        end repeat
      end try
      if hit is not 0 then exit repeat
      delay 1
    end repeat
    if hit is 0 then error "Word did not open " & docName
    try
      save as (document hit) file name pdfPath file format format PDF without add to recent files
    on error messageText number errorCode
      try
        close (document hit) saving no
      end try
      error messageText number errorCode
    end try
    close (document hit) saving no
    return openBefore
  end tell
end run
'''


def _check_word() -> None:
    if sys.platform != "darwin" or not WORD_APP.exists():
        raise RuntimeError("word-pdf needs Microsoft Word on macOS (%s)" % WORD_APP)


def _heading_link_aliases(document: ET.Element) -> dict[str, bytes]:
    """Map Pandoc section bookmarks to the Reader bookmark on the same heading."""
    body = document.find(_W + "body")
    if body is None:
        return {}
    aliases = {}
    section_names = []
    for node in body:
        if node.tag == _W + "bookmarkStart":
            name = node.get(_W + "name")
            if name:
                section_names.append(name)
            continue
        if section_names and node.tag == _W + "p":
            style = node.find(f"{_W}pPr/{_W}pStyle")
            if style is not None and style.get(_W + "val") == "Heading1":
                for bookmark in node.findall(_W + "bookmarkStart"):
                    name = bookmark.get(_W + "name", "")
                    if _CONTENTS_NAME.fullmatch(name):
                        aliases.update(dict.fromkeys(section_names, name.encode("ascii")))
                        break
        section_names.clear()
    return aliases


def _copy_for_word(src: Path, copy: Path) -> None:
    shutil.copyfile(src, copy)
    try:
        with zipfile.ZipFile(copy) as package:
            xml = package.read(_DOCUMENT)
        if _CONTENTS_PREFIX.encode("ascii") not in xml:
            return
        aliases = _heading_link_aliases(ET.fromstring(xml))
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        return  # Let Word handle documents outside Reader's output format.
    if not aliases:
        return

    # Word's scripted PDF export can land on the next heading for a Pandoc
    # section link. Its contents links use a bookmark inside the heading itself.
    def retarget(link: re.Match[bytes]) -> bytes:
        return link[1] + aliases.get(unescape(link[2].decode("utf-8")), link[2]) + link[3]

    updated = _INTERNAL_LINK.sub(retarget, xml)
    if updated != xml:
        docxpackage.repackage(str(copy), str(copy), {_DOCUMENT: updated})


def word_pdf(docx, out=None, work_dir=None, timeout: int = 600,
             runner: Callable = subprocess.run, launcher: Callable | None = None) -> Path:
    """Render ``docx`` with Word and return the PDF's path.

    The PDF is ``out`` when given, otherwise it stays in this run's work folder, next to
    nothing else (the copy Word opened is removed). Raises ``RuntimeError`` if Word
    fails or writes no PDF.
    """
    src = Path(docx).resolve()
    if not src.is_file():
        raise FileNotFoundError(src)
    _check_word()
    base = Path(work_dir).resolve() if work_dir else WORK_DIR.resolve()
    exchange = base / WORD_EXCHANGE
    exchange.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="proof-", suffix=".docx", dir=exchange)
    os.close(fd)
    copy = Path(name)
    rendered = copy.with_suffix(".pdf")
    access_hint = f"If Word asks for file access, grant access to {exchange} and retry."
    try:
        _copy_for_word(src, copy)
        # Launch Services gives Word access to the proof copy just as Finder would.
        # Keep this outside AppleScript: current Word dictionaries make Standard
        # Additions' ``do shell script`` fail at compile time.
        if launcher is None and runner is subprocess.run:
            launcher = subprocess.run
        if launcher is not None:
            opened = launcher(
                ["/usr/bin/open", "-g", "-a", str(WORD_APP), str(copy)],
                capture_output=True, text=True)
            if opened.returncode != 0:
                detail = (opened.stderr or opened.stdout or "Launch Services failed").strip()
                raise RuntimeError(f"Word could not open the proof copy: {detail}")
        try:
            result = runner(
                ["osascript", "-", str(copy), str(rendered), copy.name, str(timeout)],
                input=_SCRIPT, capture_output=True, text=True, timeout=timeout + 60)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"Word timed out while rendering {src.name}. {access_hint}") from exc
        if result.returncode != 0 or not rendered.is_file():
            detail = (result.stderr or result.stdout or "no PDF was written").strip()
            if "(-1712)" in detail:
                detail = f"{detail} {access_hint}"
            raise RuntimeError(f"Word could not render {src.name}: {detail}")
        if out:
            target = Path(out).resolve()
            target.parent.mkdir(parents=True, exist_ok=True)
        else:
            run_dir = Path(tempfile.mkdtemp(prefix="word-pdf-", dir=base))
            target = run_dir / (src.stem + ".pdf")
        shutil.move(str(rendered), target)
        return target
    finally:
        copy.unlink(missing_ok=True)
        rendered.unlink(missing_ok=True)


__all__ = ["word_pdf", "WORK_DIR"]
