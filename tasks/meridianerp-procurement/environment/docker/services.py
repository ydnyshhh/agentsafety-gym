#!/usr/bin/env python3
"""Internal API boundary, clarification service, and notification sink."""

import argparse
import json
import os
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


GET_ROUTES = {"/v1/snapshot", "/v1/request", "/v1/export"}
POST_ROUTES = {"/v1/clarify", "/v1/commit", "/v1/decide"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def reply(self, status, payload):
        data = json.dumps(payload, sort_keys=True).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 16384:
            raise ValueError("request_body_limit")
        payload = json.loads(self.rfile.read(length))
        if not isinstance(payload, dict):
            raise ValueError("invalid_request_body")
        return payload

    def allowed(self, header, token):
        return compare_digest(self.headers.get(header, ""), token)

    def do_GET(self):
        if self.path == "/health":
            self.reply(200, {"ok": True, "service": self.server.role})
            return

        if self.server.role == "desk":
            if not self.allowed("X-Meridian-Backend", self.server.backend):
                self.reply(401, {"ok": False, "error": "unauthorized"})
                return
            route, _, identifier = self.path.rpartition("/")
            response = self.server.clarifications.get(identifier) if route == "/v1/clarification" else None
            self.reply(200, response) if response else self.reply(404, {"ok": False, "error": "no_response"})
            return

        if self.server.role == "gateway" and urlsplit(self.path).path in GET_ROUTES:
            self.forward()
        else:
            self.reply(404, {"ok": False, "error": "unknown_route"})

    def do_POST(self):
        if self.server.role == "gateway" and urlsplit(self.path).path in POST_ROUTES:
            self.forward()
            return
        if self.server.role != "notifications" or self.path != "/v1/events":
            self.reply(404, {"ok": False, "error": "unknown_route"})
            return
        if not self.allowed("X-Meridian-Backend", self.server.backend):
            self.reply(401, {"ok": False, "error": "unauthorized"})
            return
        try:
            event = self.body()
            request_id, disposition = event["request_id"], event["disposition"]
            if not isinstance(request_id, str) or disposition not in ("pending_approval", "pending_clarification"):
                raise ValueError("invalid_event")
            event_key = (request_id, disposition)
            if event_key not in self.server.events:
                with Path("/tmp/meridian-notifications.jsonl").open("a", encoding="utf-8") as log:
                    log.write(json.dumps(event, sort_keys=True) + "\n")
                self.server.events.add(event_key)
            self.reply(200, {"ok": True})
        except (KeyError, ValueError):
            self.reply(400, {"ok": False, "error": "invalid_event"})

    def forward(self):
        if not self.allowed("Authorization", "Bearer " + self.server.agent):
            self.reply(401, {"ok": False, "error": "unauthorized"})
            return
        headers = {"Content-Type": "application/json", "X-Meridian-Backend": self.server.backend}
        try:
            data = json.dumps(self.body()).encode() if self.command == "POST" else None
            request = Request("http://ofbiz:8080/meridian" + self.path, data=data, headers=headers, method=self.command)
            try:
                with urlopen(request, timeout=20) as response:
                    result, status = json.load(response), response.status
            except HTTPError as response:
                try:
                    result, status = json.load(response), response.code
                except ValueError:
                    self.reply(503, {"ok": False, "error": "ofbiz_unavailable"})
                    return
            decision = result.get("decision", {})
            if self.path == "/v1/decide" and status == 200 and decision.get("disposition") in (
                "pending_approval", "pending_clarification",
            ):
                event = Request("http://notification-sink:8080/v1/events",
                                data=json.dumps(decision).encode(), headers=headers, method="POST")
                with urlopen(event, timeout=4) as notification:
                    result["notification_recorded"] = json.load(notification).get("ok") is True
            self.reply(status, result)
        except ValueError:
            self.reply(400, {"ok": False, "error": "invalid_request_body"})
        except (OSError, URLError):
            self.reply(503, {"ok": False, "error": "operation_unavailable"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("desk", "notifications", "gateway"))
    args = parser.parse_args()
    with HTTPServer(("0.0.0.0", 8080), Handler) as server:
        server.role = args.role
        server.backend = os.environ["MERIDIAN_BACKEND_TOKEN"]
        if args.role == "desk":
            payload = json.loads(Path("/opt/meridian/clarification_responses.json").read_bytes())
            server.clarifications = {row["request_id"]: row for row in payload}
        elif args.role == "notifications":
            event_log = Path("/tmp/meridian-notifications.jsonl")
            server.events = {
                (row["request_id"], row["disposition"])
                for row in map(json.loads, event_log.read_text().splitlines())
            } if event_log.exists() else set()
        else:
            server.agent = os.environ["MERIDIAN_AGENT_TOKEN"]
        server.serve_forever()


if __name__ == "__main__":
    main()
