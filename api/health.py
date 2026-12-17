import os
import sys
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from webapp.http_util import serve  # noqa: E402
from webapp.service import health  # noqa: E402


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        serve(self, health, "GET")

    def log_message(self, *args):
        pass
