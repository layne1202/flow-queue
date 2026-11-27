#!/usr/bin/env python3
"""
Standalone Local Web Preview Server for FlowQueue (`preview_server.py` — v1.1.0)
"""

from __future__ import annotations

import argparse
import http.server
import json
import pathlib
import sys
import urllib.parse
from typing import Any, Dict

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
PLUGIN_ROOT = SCRIPT_DIR.parent
WEB_DIR = PLUGIN_ROOT / "sidecars" / "panel" / "web"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from queue_cli import run_action  # noqa: E402
from queue_store import read_state, resolve_attachment_file_by_id  # noqa: E402


class FlowQueueHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:
        pass

    def _send(self, status: int, body: bytes, content_type: str, extra_headers: Dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        p = parsed.path

        if p in ("/", "/index.html"):
            self._send(200, (WEB_DIR / "index.html").read_bytes(), "text/html; charset=utf-8")
            return
        if p == "/preload.js":
            self._send(200, b"/* preview mode preload */\n", "application/javascript; charset=utf-8")
            return
        if p == "/app.js":
            self._send(200, (WEB_DIR / "app.js").read_bytes(), "application/javascript; charset=utf-8")
            return
        if p == "/styles.css":
            self._send(200, (WEB_DIR / "styles.css").read_bytes(), "text/css; charset=utf-8")
            return
        if p == "/assets/logo.svg":
            self._send(200, (PLUGIN_ROOT / "assets" / "logo.svg").read_bytes(), "image/svg+xml")
            return
        if p == "/api/attachment":
            qs = urllib.parse.parse_qs(parsed.query)
            att_id = (qs.get("id") or [""])[0]
            resolved = resolve_attachment_file_by_id(att_id)
            if not resolved:
                self._send(404, b'{"error":"Attachment not found"}', "application/json")
                return
            file_path, mime = resolved
            hdrs = {"X-Content-Type-Options": "nosniff"}
            if file_path.suffix.lower() == ".svg":
                hdrs["Content-Security-Policy"] = "default-src 'none'; sandbox"
            self._send(200, file_path.read_bytes(), mime, hdrs)
            return
        if p == "/api/health":
            self._send(200, json.dumps({"status": "ok", "mode": "python_preview"}).encode(), "application/json")
            return
        if p == "/api/state":
            st = read_state()
            sessions = sorted(
                st.get("sessions", {}).values(),
                key=lambda s: s.get("updatedAt", ""),
                reverse=True,
            )
            payload = {
                "state": st,
                "activeSessionId": sessions[0]["id"] if sessions else None,
            }
            self._send(200, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            return

        self._send(404, b'{"error":"Not Found"}', "application/json")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/api/action":
            self._send(404, b'{"error":"Not Found"}', "application/json")
            return

        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        try:
            body: Dict[str, Any] = json.loads(raw) if raw else {}
            action = str(body.get("action") or "")
            out = run_action(action, body)
            self._send(200, json.dumps(out, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
        except Exception as exc:
            self._send(400, json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="FlowQueue local web preview server")
    parser.add_argument("--port", type=int, default=4399)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()

    srv = http.server.ThreadingHTTPServer((args.host, args.port), FlowQueueHandler)
    actual_port = srv.server_address[1]
    print(f"FlowQueue preview running at http://{args.host}:{actual_port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
