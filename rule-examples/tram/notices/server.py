"""Serve the notices of a day to the platform board."""

import os
from http.server import BaseHTTPRequestHandler, HTTPServer

import psycopg

PORT = int(os.environ["NOTICES_PORT"])
# The column `day` is a DATE, so PostgreSQL refuses any other text with an error.
NOTICES = "SELECT text FROM notices WHERE day = %s::date"


class Notices(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        day = self.path.removeprefix("/notices/")
        with psycopg.connect(os.environ["DATABASE_URL"]) as connection:
            texts = [text for (text,) in connection.execute(NOTICES, (day,))]
        self.send_response(200)
        self.end_headers()
        self.wfile.write("\n".join(texts).encode())


if __name__ == "__main__":
    HTTPServer(("", PORT), Notices).serve_forever()
