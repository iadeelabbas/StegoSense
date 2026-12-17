import base64
import io
import json
import threading
import urllib.error
import urllib.request
from http.server import HTTPServer

import numpy as np
import pytest
from PIL import Image

from ai_detection.detection import MODELS_DIR
import os

from webapp import devserver, http_util, service

models_present = os.path.exists(os.path.join(MODELS_DIR, "random_forest.npz"))


def _png(n=160, seed=3, fmt="PNG") -> str:
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:n, 0:n]
    base = 120 + 50 * np.sin(x / 9.0) * np.cos(y / 12.0)
    arr = np.clip(np.stack([base + 8 * c for c in range(3)], -1) + rng.normal(0, 1, (n, n, 3)), 0, 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format=fmt)
    return base64.b64encode(buf.getvalue()).decode()


@pytest.fixture(scope="module")
def server():
    srv = devserver.make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def post(base, path, body, raw=False):
    data = body if raw else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_hide_then_extract_over_http(server):
    st, out = post(server, "/api/hide", {"image": _png(), "message": "hello ✓ web", "key": "k3y"})
    assert st == 200 and out["payload_bytes"] > 53 and out["psnr"] > 50
    st, got = post(server, "/api/extract", {"image": out["image"], "key": "k3y"})
    assert (st, got["message"]) == (200, "hello ✓ web")


def test_wrong_key_gives_reason(server):
    _, out = post(server, "/api/hide", {"image": _png(), "message": "secret", "key": "right"})
    st, err = post(server, "/api/extract", {"image": out["image"], "key": "wrong"})
    assert st == 400 and "key" in err["error"].lower()


def test_validation_errors(server):
    assert post(server, "/api/hide", {"image": _png(), "message": "", "key": "k"})[0] == 400
    assert post(server, "/api/hide", {"image": _png(), "message": "x", "key": ""})[0] == 400
    assert post(server, "/api/hide", {"image": "!!!", "message": "x", "key": "k"})[0] == 400
    assert post(server, "/api/hide", {"image": _png(fmt="JPEG"), "message": "x", "key": "k"})[0] == 400
    assert post(server, "/api/hide", {"image": _png(n=8), "message": "x" * 500, "key": "k"})[0] == 400
    assert post(server, "/api/extract", b"not json", raw=True)[0] == 400
    assert post(server, "/api/extract", b"[1]", raw=True)[0] == 400


def test_upload_limit(server):
    big = base64.b64encode(np.random.default_rng(0).bytes(service.MAX_UPLOAD_BYTES + 10)).decode()
    st, err = post(server, "/api/detect", {"image": big})
    assert st == 413 and "2 MB" in err["error"]


@pytest.mark.skipif(not models_present, reason="models not trained")
def test_detect_response(server):
    st, out = post(server, "/api/detect", {"image": _png(192), "key": ""})
    assert st == 200
    for k in ("title", "sentence", "level", "stego_probability", "predictions", "anomaly_density"):
        assert k in out
    assert out["level"] in {"good", "bad", "warn"} and set(out["predictions"]) == {"Decision Tree", "Random Forest"}


@pytest.mark.skipif(not models_present, reason="models not trained")
def test_detect_confirms_key(server):
    _, out = post(server, "/api/hide", {"image": _png(192), "message": "tiny", "key": "abc"})
    st, det = post(server, "/api/detect", {"image": out["image"], "key": "abc"})
    assert st == 200 and det["key_payload"] and det["title"] == "Hidden payload confirmed" and det["heat"]
    st, det = post(server, "/api/detect", {"image": out["image"], "key": "nope"})
    assert det["key_checked"] and det["key_payload"] is None


def test_static_and_traversal(server):
    with urllib.request.urlopen(server + "/") as r:
        assert r.status == 200 and b"StegoSense" in r.read()
    for bad in ("/../README.md", "/%2e%2e/README.md", "/api/unknown"):
        try:
            urllib.request.urlopen(server + bad)
            raise AssertionError(bad)
        except urllib.error.HTTPError as e:
            assert e.code == 404


def test_internal_errors_do_not_leak(monkeypatch):
    def boom(_req):
        raise RuntimeError("secret internal detail /home/user/key=abc")
    st, data = http_util.process(boom, b"{}")
    assert st == 500 and "secret" not in json.dumps(data)


def test_vercel_style_handlers():
    """The classes in api/*.py are what Vercel runs; exercise them directly."""
    import importlib
    for name, path, body in (("detect", "/", {"image": _png(192)}), ("hide", "/", {"image": _png(), "message": "m", "key": "k"})):
        mod = importlib.import_module(f"api.{name}")
        srv = HTTPServer(("127.0.0.1", 0), mod.handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            st, out = post(f"http://127.0.0.1:{srv.server_address[1]}", path, body)
            assert st == 200 or (name == "detect" and not models_present)
        finally:
            srv.shutdown()
    mod = importlib.import_module("api.health")
    srv = HTTPServer(("127.0.0.1", 0), mod.handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/") as r:
        assert "ok" in json.loads(r.read())
    srv.shutdown()
