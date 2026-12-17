import os
import sys
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from webapp.http_util import serve  # noqa: E402
from webapp.service import detect  # noqa: E402


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        serve(self, detect)

    def log_message(self, *args):      # never log request details
        pass
