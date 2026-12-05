"""Expose the private V0 Storage bucket to the immutable legacy application."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


OBJECT = re.compile(r"/object/(authenticated/)?tc-directory-reports/[a-f0-9-]{36}/[a-f0-9-]{36}\.csv")
LIMIT = 1_048_576


class Relay(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, code, body, content_type="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            return self.reply(200, b'{"state":"ready"}')
        return self.forward()

    def do_POST(self):
        return self.forward()

    def forward(self):
        match = OBJECT.fullmatch(self.path)
        token = self.headers.get("Authorization", "")
        if (not match or (match.group(1) is not None) != (self.command == "GET")
                or not token.startswith("Bearer ") or len(token) > 8192):
            return self.reply(404, b'{"error":"resource_not_found"}')
        body = None
        if self.command == "POST":
            length = self.headers.get("Content-Length", "")
            if not length.isascii() or not length.isdecimal() or len(length) > 7 or not 0 < int(length) <= LIMIT:
                return self.reply(400, b'{"error":"invalid_request"}')
            body = self.rfile.read(int(length))
        request = Request("http://storage:5000" + self.path, data=body, method=self.command,
                          headers={"Authorization": token, "Content-Type": "text/csv", "x-upsert": "false"})
        try:
            with urlopen(request, timeout=10) as response:
                result = response.read(LIMIT + 1)
                content_type, status = response.headers.get_content_type(), response.status
        except HTTPError as exc:
            return self.reply(exc.code, b'{"error":"storage_rejected"}')
        except (URLError, TimeoutError):
            return self.reply(503, b'{"error":"storage_unavailable"}')
        if len(result) > LIMIT:
            return self.reply(503, b'{"error":"storage_unavailable"}')
        return self.reply(status, result, content_type)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8094), Relay).serve_forever()
