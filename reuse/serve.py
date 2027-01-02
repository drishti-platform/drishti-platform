# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The consumer's web server: its own files, the Elements release tree, and the Rachana package's assets served by the package itself
(drishti_rachana.assets), under a strict Content-Security-Policy. Standard library only."""
from __future__ import annotations

import mimetypes
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; "
       "connect-src 'self'; worker-src 'self' blob:; base-uri 'none'; form-action 'none'; object-src 'none'")


def asset_finder(rachana: Path):
    sys.path.insert(0, str(rachana.parent))
    try:
        from drishti_rachana import assets
    finally:
        sys.path.remove(str(rachana.parent))
    if not Path(assets.__file__).is_relative_to(rachana):
        raise RuntimeError(f"an installed drishti_rachana ({assets.__file__}) hides the package under proof")
    return assets.find


def below(root: Path, rel: str) -> bytes | None:
    path = (root / rel).resolve()
    return path.read_bytes() if path.is_relative_to(root.resolve()) and path.is_file() else None


def serve(elements: Path, rachana: Path) -> ThreadingHTTPServer:
    find = asset_finder(rachana)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            area, _, rel = self.path.split("?")[0].lstrip("/").partition("/")
            body = kind = None
            if area == "rachana-release":
                found = find(rel)
                body, kind = found if found else (None, None)
            elif area in ("elements-release", "consumer"):
                body = below(elements if area == "elements-release" else HERE / "consumer", rel)
                kind = "text/javascript" if rel.endswith((".js", ".mjs")) else mimetypes.guess_type(rel)[0] or "application/octet-stream"
            if body is None:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Security-Policy", CSP)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
