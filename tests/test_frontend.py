import os
import shutil
import subprocess
import threading

import pytest

from ai_detection.detection import MODELS_DIR
from webapp import devserver

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
node = shutil.which("node")
png = os.path.join(ROOT, "dataset", "clean", "img_0007.png")


@pytest.mark.skipif(not node, reason="Node.js not installed")
@pytest.mark.skipif(not os.path.exists(png), reason="sample image not available")
@pytest.mark.skipif(not os.path.exists(os.path.join(MODELS_DIR, "random_forest.npz")), reason="models not trained")
def test_frontend_flows():
    srv = devserver.make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        out = subprocess.run([node, os.path.join(ROOT, "tests", "frontend", "app.test.mjs"),
                              str(srv.server_address[1]), png], capture_output=True, text=True, timeout=120)
    finally:
        srv.shutdown()
    assert out.returncode == 0, out.stdout + out.stderr
    assert "frontend flows OK" in out.stdout
