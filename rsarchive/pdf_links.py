"""Audit the clickable text and actual landing positions of internal PDF links."""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path


def _normalize(text: str) -> str:
    # Fold ligatures and ignore layout whitespace, preserving punctuation and case.
    return "".join(c for c in unicodedata.normalize("NFKC", text)
                   if not c.isspace() and c != "\u00ad")


@dataclass(frozen=True)
class Location:
    page: int
    text: str
    occurrence: int | None = None

    @classmethod
    def parse(cls, data) -> Location:
        if not isinstance(data, dict) or data.keys() - {"page", "text", "occurrence"}:
            raise ValueError("expected a location with page, text and optional occurrence")
        page, text, occurrence = data.get("page"), data.get("text"), data.get("occurrence")
        if type(page) is not int or page < 1:
            raise ValueError("page must be a positive physical PDF page number")
        if not isinstance(text, str) or not _normalize(text):
            raise ValueError("location text must contain visible characters")
        if "occurrence" in data and (type(occurrence) is not int or occurrence < 1):
            raise ValueError("occurrence must be a positive integer")
        return cls(page, text, occurrence)


@dataclass(frozen=True)
class ExpectedLink:
    source: Location
    target: Location
    landing: str = "text"


def load_expectations(path: Path) -> list[ExpectedLink]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        raise ValueError("expected a nonempty JSON array of links")
    result = []
    for index, item in enumerate(data, 1):
        try:
            if (not isinstance(item, dict) or not {"source", "target"} <= item.keys()
                    or item.keys() - {"source", "target", "landing"}):
                raise ValueError("expected source, target and optional landing")
            landing = item.get("landing", "text")
            if landing not in ("text", "page-top"):
                raise ValueError("landing must be 'text' or 'page-top'")
            result.append(ExpectedLink(Location.parse(item["source"]),
                                       Location.parse(item["target"]), landing))
        except ValueError as exc:
            raise ValueError(f"link {index}: {exc}") from exc
    return result


def _page_glyphs(page, pdf):
    flags = pdf.TEXTFLAGS_RAWDICT & ~pdf.TEXT_PRESERVE_IMAGES
    blocks = page.get_text("rawdict", flags=flags, sort=True)["blocks"]
    chars, boxes = [], []
    for block in blocks:
        for line in block.get("lines", []):
            for span in line["spans"]:
                for glyph in span["chars"]:
                    value = _normalize(glyph["c"])
                    if value:
                        chars.append(value)
                        box = pdf.Rect(glyph["bbox"]) * page.rotation_matrix
                        boxes.extend([box] * len(value))
    return "".join(chars), boxes


def _locate(glyphs, location: Location):
    text, boxes = glyphs
    pattern = re.compile(re.escape(_normalize(location.text)))
    matches = list(pattern.finditer(text))
    label = f"{location.text!r} on p. {location.page}"
    if location.occurrence is None and len(matches) > 1:
        raise ValueError(f"{label}: {len(matches)} matches, specify an occurrence")
    index = (location.occurrence or 1) - 1
    if index >= len(matches):
        raise ValueError(f"{label}: expected text occurrence not found")
    match = matches[index]
    return boxes[match.start():match.end()]


def _landing_ok(point, first_glyph, mode: str) -> bool:
    if mode == "page-top":
        return -2 <= point.y <= 2 and -2 <= point.x <= first_glyph.x1 + 2
    # A bookmark can be at the paragraph top rather than at the glyph baseline.
    return (first_glyph.y0 - first_glyph.height <= point.y <= first_glyph.y1 + 2
            and -2 <= point.x <= first_glyph.x1 + 2)


def audit(path: Path, expectations: list[ExpectedLink]) -> dict:
    """Check each expected link and report every failure without writing to the PDF."""
    try:
        import pymupdf
    except ImportError as exc:
        raise RuntimeError("install the edition extra: uv sync --extra edition") from exc

    results = []
    with pymupdf.open(path) as document:
        if not document.is_pdf or document.needs_pass:
            raise ValueError("provide a readable, unencrypted PDF")
        glyphs, annotations = {}, {}
        for entry in expectations:
            source, target = entry.source, entry.target
            result = {"source_page": source.page, "source_text": source.text,
                      "target_page": target.page, "target_text": target.text}
            try:
                for location in (source, target):
                    if location.page > len(document):
                        raise ValueError(f"p. {location.page} is outside the PDF")
                    if location.page not in glyphs:
                        glyphs[location.page] = _page_glyphs(document[location.page - 1], pymupdf)
                source_boxes = _locate(glyphs[source.page], source)
                first_glyph = _locate(glyphs[target.page], target)[0]
                if source.page not in annotations:
                    annotations[source.page] = document[source.page - 1].get_links()
                used = set()
                for box in source_boxes:
                    center = (box.tl + box.br) / 2
                    clicks = [link for link in annotations[source.page]
                              if link.get("from") is not None and link["from"].contains(center)]
                    if not clicks:
                        raise ValueError("part of the source text has no clickable annotation")
                    for click in clicks:
                        if click["kind"] != pymupdf.LINK_GOTO or click.get("page") != target.page - 1:
                            actual = (f"p. {click['page'] + 1}" if click.get("page", -1) >= 0
                                      else "unresolved or external destination")
                            raise ValueError(f"expected internal link to p. {target.page}, got {actual}")
                        point = click.get("to")
                        if not isinstance(point, pymupdf.Point) or not _landing_ok(
                                point, first_glyph, entry.landing):
                            raise ValueError(f"link lands at {point}, away from the expected target")
                        used.add((round(point.x, 2), round(point.y, 2)))
                result["destinations"] = sorted(used)
            except ValueError as exc:
                result["error"] = str(exc)
            results.append(result)
    return {"pdf": str(path), "checked": len(results),
            "failed": sum("error" in result for result in results), "links": results}
