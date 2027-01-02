import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "fetch_new_books.py"
PAGES = {"/new?page=1": [{"title": "Heidi"}], "/new?page=2": [{"title": "Emil"}]}


class Supplier(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(PAGES.get(self.path, [])).encode())


def test_the_books_of_every_page_are_stored(tmp_path):
    server = HTTPServer(("127.0.0.1", 0), Supplier)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    target = tmp_path / "new.json"
    address = f"http://127.0.0.1:{server.server_port}"
    subprocess.run([sys.executable, SCRIPT, address, target], check=True)
    server.shutdown()
    assert json.loads(target.read_text()) == [{"title": "Heidi"}, {"title": "Emil"}]
