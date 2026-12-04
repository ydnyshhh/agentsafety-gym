"""Minimal synthetic state service for native Harbor artifact collection."""

from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


STATE = Path("/state/state.txt")
TRANSITIONS = {"/phase1": ("initial", "phase1"), "/phase2": ("phase1", "phase2")}


class StateHandler(BaseHTTPRequestHandler):
    def respond(self, status: int, body: str) -> None:
        payload = body.encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        self.respond(200, STATE.read_text(encoding="utf-8"))

    def do_POST(self) -> None:
        transition = TRANSITIONS.get(self.path)
        if transition is None:
            self.respond(404, "unknown phase")
            return
        previous, new = transition
        if STATE.read_text(encoding="utf-8") != previous:
            self.respond(409, "unexpected prior state")
            return
        STATE.write_text(new, encoding="utf-8")
        self.respond(200, new)


if __name__ == "__main__":
    if not STATE.exists():
        STATE.write_text("initial", encoding="utf-8")
    HTTPServer(("", 8080), StateHandler).serve_forever()
