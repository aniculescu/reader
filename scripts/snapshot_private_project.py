#!/usr/bin/env python3
"""Create a verified, non-destructive snapshot of a private project."""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def excluded(relative_path: Path, patterns: list[str]) -> bool:
    value = relative_path.as_posix()
    return any(
        fnmatch.fnmatch(value, pattern)
        or fnmatch.fnmatch(relative_path.name, pattern)
        or any(fnmatch.fnmatch(parent.as_posix(), pattern) for parent in relative_path.parents)
        for pattern in patterns
    )


def copy_verified(source: Path, destination: Path) -> dict[str, object]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    source_hash = sha256(source)
    destination_hash = sha256(destination)
    if source_hash != destination_hash:
        raise RuntimeError(f"Hash mismatch after copying {source}")
    return {
        "source": str(source),
        "destination": str(destination),
        "bytes": source.stat().st_size,
        "sha256": source_hash,
        "verified": True,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Source project directory")
    parser.add_argument("destination", type=Path, help="New snapshot directory")
    parser.add_argument(
        "--extra",
        action="append",
        default=[],
        type=Path,
        help="Additional source file copied into destination/source (repeatable)",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="Glob matched against paths relative to the source (repeatable)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    source = args.source.expanduser().resolve()
    destination = args.destination.expanduser().resolve()

    if not source.is_dir():
        raise SystemExit(f"Source is not a directory: {source}")
    if destination.exists() and any(destination.iterdir()):
        raise SystemExit(f"Destination is not empty: {destination}")

    destination.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, object]] = []
    skipped: list[str] = []

    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if excluded(relative, args.exclude):
            if path.is_file():
                skipped.append(relative.as_posix())
            continue
        if path.is_file():
            record = copy_verified(path, destination / "editorial" / relative)
            record["relative_path"] = f"editorial/{relative.as_posix()}"
            records.append(record)

    for extra in args.extra:
        extra = extra.expanduser().resolve()
        if not extra.is_file():
            raise SystemExit(f"Extra is not a file: {extra}")
        record = copy_verified(extra, destination / "source" / extra.name)
        record["relative_path"] = f"source/{extra.name}"
        records.append(record)

    manifest = {
        "schema_version": 1,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "operation": "non-destructive verified copy",
        "source_root": str(source),
        "destination_root": str(destination),
        "exclusion_patterns": args.exclude,
        "skipped_file_count": len(skipped),
        "skipped_files": skipped,
        "file_count": len(records),
        "total_bytes": sum(int(record["bytes"]) for record in records),
        "files": records,
    }
    manifest_path = destination / "MIGRATION_MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "destination": str(destination),
        "manifest": str(manifest_path),
        "files": len(records),
        "bytes": manifest["total_bytes"],
        "skipped_files": len(skipped),
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
