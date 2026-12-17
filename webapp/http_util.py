"""HTTP glue shared by the Vercel handlers and the local dev server."""
from __future__ import annotations

import json

from .service import call

MAX_BODY = 4_400_000                       # below Vercel's 4.5 MB request limit


def process(func, body: bytes | None, method: str = "POST") -> tuple[int, dict]:
    if method == "GET":
        return call(func, {})
    if not body:
        return 400, {"error": "Empty request."}
    try:
        req = json.loads(body)
    except ValueError:
        return 400, {"error": "The request is not valid JSON."}
    if not isinstance(req, dict):
        return 400, {"error": "The request must be a JSON object."}
    return call(func, req)


def serve(handler, func, method: str = "POST") -> None:
    """Respond on a BaseHTTPRequestHandler."""
    body = None
    if method == "POST":
        try:
            length = int(handler.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length > MAX_BODY:
            return send(handler, 413, {"error": "The upload is too large. Use an image under 2 MB."})
        body = handler.rfile.read(length) if length > 0 else b""
    status, data = process(func, body, method)
    send(handler, status, data)


def send(handler, status: int, data: dict) -> None:
    payload = json.dumps(data).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(payload)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(payload)
