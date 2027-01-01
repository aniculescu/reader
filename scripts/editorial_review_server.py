"""Serve the local review UI: wording corrections, catalog entries, or both.

Usage: uv run python scripts/editorial_review_server.py [--items PATH --decisions PATH]
                                                        [--catalog [DB]]
Wording: the items file is never modified; every decision is appended to a JSONL file.
Catalog: decisions are written to catalog.db (see rsarchive/catalog/review_queue.py).
"""

import argparse
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from urllib.parse import parse_qs, urlsplit

from rsarchive.catalog import db, review_queue


HTML = Path(__file__).with_name("editorial_review.html")
CATALOG_HTML = Path(__file__).with_name("catalog_review.html")
STATUSES = {"pending", "approved", "rejected"}


def load_items(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("Items must be an object containing an items array")
    ids = [item.get("id") for item in data["items"]]
    if not all(isinstance(value, str) and value for value in ids) or len(ids) != len(set(ids)):
        raise ValueError("Every item needs a unique, nonempty id")
    return data


def load_decisions(path: Path, valid_ids: set[str]) -> dict:
    latest = {}
    if not path.exists():
        return latest
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("id") not in valid_ids or event.get("status") not in STATUSES:
            raise ValueError(f"Invalid decision at line {number} of {path}")
        latest[event["id"]] = event
    return latest


def make_handler(items_path: Path | None = None, decisions_path: Path | None = None,
                 catalog_path: Path | None = None):
    wording = items_path is not None
    data = load_items(items_path) if wording else {"items": []}
    valid_ids = {item["id"] for item in data["items"]}
    latest = load_decisions(decisions_path, valid_ids) if wording else {}
    if catalog_path is not None and not catalog_path.is_file():
        raise ValueError(f"No catalog at {catalog_path}")
    modes = {"wording": wording, "catalog": catalog_path is not None}
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def send_json(self, value, status=200):
            body = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def local_host(self):
            # Refuse other host names, so a web page elsewhere cannot reach this server
            # by pointing its own name at 127.0.0.1.
            host = self.headers.get("Host", "")
            if host in (f"127.0.0.1:{self.server.server_port}",
                        f"localhost:{self.server.server_port}"):
                return True
            self.send_json({"error": "Invalid host"}, 403)
            return False

        def send_page(self, path):
            body = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def catalog_get(self, route, query):
            args = {k: v[-1] for k, v in parse_qs(query).items()}
            try:
                with lock, closing(db.connect(str(catalog_path))) as conn:
                    if route == "/api/catalog/counts":
                        value = review_queue.counts(conn)
                    elif route == "/api/catalog/choices":
                        value = review_queue.choices(conn, args.get("ga", ""))
                    elif route == "/api/catalog/volume":
                        value = review_queue.volume_overview(conn, args.get("ga", ""))
                    elif route == "/api/catalog/by-volume":
                        value = review_queue.by_volume(
                            conn, args.get("status", "proposed"), ga=args.get("ga", ""),
                            query=args.get("q", ""), kind_of=args.get("category", ""))
                    else:
                        value = review_queue.queue(
                            conn, args.get("kind", "refs"), args.get("status", "proposed"),
                            ga=args.get("ga", ""), query=args.get("q", ""),
                            kind_of=args.get("category", ""), offset=int(args.get("offset", "0")))
            except (ValueError, KeyError) as exc:
                self.send_json({"error": str(exc.args[0] if exc.args else exc)}, 400)
                return
            self.send_json(value)

        def catalog_post(self, value):
            try:
                with lock, closing(db.connect(str(catalog_path))) as conn:
                    kind, key = str(value.get("kind")), str(value.get("key"))
                    if value.get("add"):
                        ids = value.get("lecture_ids")
                        review_queue.add(
                            conn, str(value.get("ga", "")), str(value.get("add")),
                            lecture_ids=None if ids is None else [int(i) for i in ids],
                            note=str(value.get("note", "")),
                            chapter=str(value.get("chapter", "")))
                    elif value.get("ga") or value.get("lecture_id"):
                        if kind != "refs":
                            raise ValueError("Only references take a target")
                        review_queue.set_target(conn, key, ga=str(value.get("ga", "")),
                                                lecture_id=str(value.get("lecture_id", "")))
                    else:
                        review_queue.decide(conn, kind, key, str(value.get("status")))
            except (ValueError, KeyError, TypeError) as exc:
                self.send_json({"error": str(exc.args[0] if exc.args else exc)}, 400)
                return
            self.send_json({"ok": True})

        def do_GET(self):
            if not self.local_host():
                return
            parts = urlsplit(self.path)
            route = parts.path
            if route == "/":
                self.send_page(HTML if wording else CATALOG_HTML)
            elif route == "/words":
                self.send_page(HTML)
            elif route == "/catalog" and catalog_path is not None:
                self.send_page(CATALOG_HTML)
            elif route == "/api/modes":
                self.send_json(modes)
            elif route.startswith("/api/catalog/") and catalog_path is not None:
                self.catalog_get(route, parts.query)
            elif route == "/api/items" and wording:
                with lock:
                    self.send_json({**data, "decisions": latest.copy()})
            elif route == "/api/export" and wording:
                with lock:
                    records = [{"id": item["id"], **latest.get(item["id"], {"status": "pending", "comment": ""})}
                               for item in data["items"]]
                self.send_json({"title": data.get("title", "Correction review"),
                                "exported_at": datetime.now(timezone.utc).isoformat(),
                                "items": records})
            elif route == "/api/health":
                self.send_json({"ok": True, "items": len(valid_ids)})
            else:
                self.send_json({"error": "Not found"}, 404)

        def do_POST(self):
            if not self.local_host():
                return
            route = urlsplit(self.path).path
            if not ((route == "/api/decision" and wording)
                    or (route == "/api/catalog/decision" and catalog_path is not None)):
                self.send_json({"error": "Not found"}, 404)
                return
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                self.send_json({"error": "Expected application/json"}, 415)
                return
            origin = self.headers.get("Origin")
            if origin and origin != f"http://{self.headers.get('Host')}":
                self.send_json({"error": "Invalid origin"}, 403)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 1 or length > 100000:
                    raise ValueError("Invalid request size")
                value = json.loads(self.rfile.read(length))
                if not isinstance(value, dict):
                    raise ValueError("Expected a JSON object")
                if route == "/api/catalog/decision":
                    self.catalog_post(value)
                    return
                item_id = value.get("id")
                status = value.get("status")
                comment = value.get("comment", "")
                if item_id not in valid_ids or status not in STATUSES:
                    raise ValueError("Unknown ID or status")
                if not isinstance(comment, str) or len(comment) > 10000:
                    raise ValueError("Comment must contain at most 10,000 characters")
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            event = {"id": item_id, "status": status, "comment": comment,
                     "saved_at": datetime.now(timezone.utc).isoformat()}
            with lock:
                decisions_path.parent.mkdir(parents=True, exist_ok=True)
                with decisions_path.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(event, ensure_ascii=False) + "\n")
                latest[item_id] = event
            self.send_json(event)

        def log_message(self, format, *args):
            pass

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--items", type=Path, help="wording corrections to review")
    parser.add_argument("--decisions", type=Path, help="JSONL ledger for those decisions")
    parser.add_argument("--catalog", type=Path, nargs="?", const=Path(db.DEFAULT_DB_PATH),
                        help="review catalog entries (default database: catalog.db)")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if (args.items is None) != (args.decisions is None):
        parser.error("--items and --decisions go together")
    if args.items is None and args.catalog is None:
        parser.error("give --items with --decisions, --catalog, or both")
    handler = make_handler(args.items, args.decisions, args.catalog)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    print(f"Review page: http://127.0.0.1:{args.port}/", flush=True)
    if args.decisions:
        print(f"Wording decisions: {args.decisions}", flush=True)
    if args.catalog:
        print(f"Catalog review: http://127.0.0.1:{args.port}/catalog ({args.catalog})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
