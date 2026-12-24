"""Serve a local, persistent correction-ledger review UI.

Usage: uv run python scripts/editorial_review_server.py --items PATH --decisions PATH
The items file is never modified. Every decision is appended to a JSONL file.
"""

import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from urllib.parse import urlsplit


HTML = Path(__file__).with_name("editorial_review.html")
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


def make_handler(items_path: Path, decisions_path: Path):
    data = load_items(items_path)
    valid_ids = {item["id"] for item in data["items"]}
    latest = load_decisions(decisions_path, valid_ids)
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

        def do_GET(self):
            route = urlsplit(self.path).path
            if route == "/":
                body = HTML.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            elif route == "/api/items":
                with lock:
                    self.send_json({**data, "decisions": latest.copy()})
            elif route == "/api/export":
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
            if urlsplit(self.path).path != "/api/decision":
                self.send_json({"error": "Not found"}, 404)
                return
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                self.send_json({"error": "Expected application/json"}, 415)
                return
            origin = self.headers.get("Origin")
            if origin and origin != f"http://127.0.0.1:{self.server.server_port}":
                self.send_json({"error": "Invalid origin"}, 403)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 1 or length > 20000:
                    raise ValueError("Invalid request size")
                value = json.loads(self.rfile.read(length))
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
    parser.add_argument("--items", type=Path, required=True)
    parser.add_argument("--decisions", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    handler = make_handler(args.items, args.decisions)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    print(f"Review page: http://127.0.0.1:{args.port}/", flush=True)
    print(f"Decisions: {args.decisions}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
