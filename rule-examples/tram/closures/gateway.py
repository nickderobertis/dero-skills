"""The public address of the closures: checks a request, then passes it on.

The closures service listens on a socket that only this gateway can reach.
"""

import http.client
import socket
from http.server import BaseHTTPRequestHandler

SERVICE = "/run/tram/closures.sock"
STOPS = range(1, 60)


class ServiceConnection(http.client.HTTPConnection):
    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(SERVICE)


class Gateway(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        stop = self.headers.get("Stop-Number", "")
        if not (stop.isascii() and stop.isdigit() and int(stop) in STOPS):
            self.send_error(400, "Stop-Number is not a stop of this network")
            return
        service = ServiceConnection("closures", timeout=5)
        service.request("POST", "/close", headers={"Stop-Number": stop})
        self.send_response(service.getresponse().status)
        self.end_headers()
