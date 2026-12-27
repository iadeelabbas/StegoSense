import base64
import io
import json
import threading
import urllib.error
import urllib.request
import os

import numpy as np
import pytest
from PIL import Image

from ai_detection.detection import MODELS_DIR
from security.steganography import embed_bytes, extract_bytes, load_png_bytes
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


def test_des_hide_then_extract_over_http(server):
    st, out = post(server, "/api/hide", {
        "image": _png(), "message": "DES ✓ web", "key": "k3y", "algorithm": "DES",
    })
    assert st == 200 and out["payload_bytes"] > 65
    st, got = post(server, "/api/extract", {"image": out["image"], "key": "k3y"})
    assert (st, got["message"]) == (200, "DES ✓ web")


def test_hide_rejects_unsupported_algorithm(server):
    st, err = post(server, "/api/hide", {
        "image": _png(), "message": "message", "key": "k3y", "algorithm": "3DES",
    })
    assert st == 400 and "AES or DES" in err["error"]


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
    for k in (
        "status", "title", "sentence", "level", "key_checked", "key_payload",
        "message", "predictions",
    ):
        assert k in out
    assert out["status"] == "model_result"
    assert out["title"] in {
        "No stego-like patterns detected",
        "Stego-like patterns detected",
        "Inconclusive — models disagree",
    }
    assert not out["key_checked"] and out["message"] is None
    assert "Decision Tree" in out["predictions"] and "Random Forest" in out["predictions"]
    for prediction in out["predictions"].values():
        assert set(prediction) == {"label"}
        assert prediction["label"] in {"Clean", "Stego"}
    labels = {prediction["label"] for prediction in out["predictions"].values()}
    if labels == {"Stego"}:
        assert out["title"] == "Stego-like patterns detected"
    elif labels == {"Clean"}:
        assert out["title"] == "No stego-like patterns detected"
    else:
        assert out["title"] == "Inconclusive — models disagree"
    assert "stego_probability" not in out
    assert "model_evaluation" not in out


@pytest.mark.skipif(not models_present, reason="models not trained")
def test_detect_confirms_key(server):
    _, out = post(server, "/api/hide", {"image": _png(192), "message": "x", "key": "abc"})
    st, det = post(server, "/api/detect", {"image": out["image"], "key": "abc"})
    assert st == 200 and det["status"] == "verified"
    assert det["key_payload"] and det["title"] == "Hidden message verified"
    assert det["message"] == "x"
    if any(prediction["label"] == "Clean" for prediction in det["predictions"].values()):
        assert "authenticated message confirms hidden content" in det["sentence"]
    st, det = post(server, "/api/detect", {"image": out["image"], "key": "nope"})
    assert det["status"] == "no_match" and det["key_checked"] and det["key_payload"] is None
    assert det["title"] == "No matching StegoSense payload"
    assert "does not prove the image is clean" in det["sentence"]


@pytest.mark.skipif(not models_present, reason="models not trained")
def test_detect_confirms_des_payload(server):
    _, out = post(server, "/api/hide", {
        "image": _png(192), "message": "DES payload", "key": "abc", "algorithm": "DES",
    })
    st, det = post(server, "/api/detect", {"image": out["image"], "key": "abc"})
    assert st == 200 and det["status"] == "verified" and det["message"] == "DES payload"


@pytest.mark.skipif(not models_present, reason="models not trained")
def test_detect_rejects_modified_authenticated_payload(server):
    _, hidden = post(server, "/api/hide", {
        "image": _png(192), "message": "tamper check", "key": "abc",
    })
    stego = load_png_bytes(base64.b64decode(hidden["image"]))
    payload = bytearray(extract_bytes(stego, "abc"))
    payload[-1] ^= 1
    modified = embed_bytes(stego, bytes(payload), "abc")
    buf = io.BytesIO()
    Image.fromarray(modified).save(buf, format="PNG")

    st, out = post(server, "/api/detect", {
        "image": base64.b64encode(buf.getvalue()).decode(), "key": "abc",
    })
    assert st == 200 and out["status"] == "authentication_failed"
    assert out["key_payload"] is None and out["message"] is None


@pytest.mark.skipif(not models_present, reason="models not trained")
def test_detect_requires_original_png(server):
    st, out = post(server, "/api/detect", {"image": _png(fmt="JPEG"), "key": "abc"})
    assert st == 200 and out["status"] == "unsupported_format"
    assert "original PNG" in out["sentence"]


def test_python_server_only_serves_api(server):
    for bad in ("/", "/index.html", "/api/unknown"):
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
