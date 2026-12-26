"""Close a stop: the service behind `gateway.py`."""

from http.server import BaseHTTPRequestHandler
from pathlib import Path

CLOSED = Path("/srv/tram/closed")


class ClosuresHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        (CLOSED / self.headers["Stop-Number"]).touch()
        self.send_response(204)
        self.end_headers()
