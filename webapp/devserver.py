"""Local server for the web version:  python -m webapp.devserver [--port 8000]

Serves public/ and the same endpoint functions that Vercel runs from api/.
Also usable on any host that can run Python.
"""
from __future__ import annotations

import argparse
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import service
from .http_util import send, serve

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLIC = os.path.join(ROOT, "public")
POST = {"hide": service.hide, "extract": service.extract, "detect": service.detect}
GET = {"results": service.results, "health": service.health}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        name = self.path.split("?")[0].removeprefix("/api/")
        if self.path.startswith("/api/") and name in POST:
            return serve(self, POST[name])
        send(self, 404, {"error": "Not found."})

    def do_GET(self):
        path = self.path.split("?")[0]
        if path.startswith("/api/"):
            name = path.removeprefix("/api/")
            if name in GET:
                return serve(self, GET[name], "GET")
            return send(self, 404, {"error": "Not found."})
        rel = "index.html" if path == "/" else path.lstrip("/")
        full = os.path.realpath(os.path.join(PUBLIC, rel))
        if not full.startswith(os.path.realpath(PUBLIC) + os.sep) or not os.path.isfile(full):
            return send(self, 404, {"error": "Not found."})
        with open(full, "rb") as fh:
            data = fh.read()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(full)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def make_server(port: int = 8000, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), Handler)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args()
    print(f"StegoSense web on http://{a.host}:{a.port}")
    make_server(a.port, a.host).serve_forever()
