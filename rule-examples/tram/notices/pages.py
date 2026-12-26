"""Serve the form with which a stop keeper changes a stop's page."""

import json
from http.server import BaseHTTPRequestHandler
from pathlib import Path

PAGES = Path("/srv/tram/pages")


class PageHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers["Content-Length"])
        body = json.loads(self.rfile.read(length))
        (PAGES / body["stop"]).write_text(body["html"], encoding="utf-8")
        self.send_response(204)
        self.end_headers()
