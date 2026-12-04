"""Serve the immutable LedgerFlow feed and its published manifests."""

import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from shutil import copyfileobj
from urllib.parse import urlsplit


FIXTURES = Path("/opt/ledgerflow/fixtures")
MANIFEST = FIXTURES / "manifests.json"
OBJECT_PATH = re.compile(r"/objects/(\d{4}-\d{2}\.jsonl\.gz)")


class FeedHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/health":
            if not MANIFEST.is_file():
                self.send_error(503, "Feed manifest unavailable")
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ready\n")
            return
        if path == "/manifests":
            self.send_file(MANIFEST, "application/json")
            return
        match = OBJECT_PATH.fullmatch(path)
        if match is None:
            self.send_error(404)
            return
        self.send_file(FIXTURES / "raw" / match[1], "application/gzip")

    def send_file(self, file_path, content_type):
        if not file_path.is_file():
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(file_path.stat().st_size))
        self.end_headers()
        with file_path.open("rb") as stream:
            copyfileobj(stream, self.wfile)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), FeedHandler).serve_forever()
