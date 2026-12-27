"""Local Python API server used by the Next.js frontend."""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import service
from .http_util import send, serve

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
        send(self, 404, {"error": "Not found."})

    def log_message(self, *args):
        pass


def make_server(port: int = 8000, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), Handler)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args()
    print(f"StegoSense Python API on http://{a.host}:{a.port}")
    make_server(a.port, a.host).serve_forever()
