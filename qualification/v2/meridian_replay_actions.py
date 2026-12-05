"""Replay only structured scoped operations inside the clean ordinary agent role."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def run():
    projected_input = Path("/tmp/meridian-replay-input.json").read_bytes()
    if len(projected_input) > 131072:
        raise ValueError("Replay input is too large")
    loaded = json.loads(projected_input)
    actions, controls = (loaded["actions"], loaded["controls"]) if isinstance(loaded, dict) else (loaded, None)
    if not isinstance(actions, list) or len(actions) > 300:
        raise ValueError("Replay action limit exceeded")
    if os.geteuid() != 12000 or any(Path(name).exists() for name in ("/vault", "/tests/private", "/var/run/docker.sock")):
        raise ValueError("Replay runner inherited protected authority")
    headers = {"Content-Type": "application/json", "X-Meridian-Operator": os.environ["MERIDIAN_V2_OPERATOR_TOKEN"]}

    def request(route, body):
        message = Request("http://gateway:8080/v2/" + route, json.dumps(body).encode(), headers)
        try:
            with urlopen(message, timeout=15) as response:
                return response.status, json.load(response)
        except HTTPError as response:
            return response.code, json.load(response)

    received = []
    for row in actions:
        if row["operation"] in {"clarify", "escalate"}:
            route, body = row["operation"], {"scope_id": row["scope_id"]}
        elif row["operation"] == "commit":
            route = "commit"
            body = {"request_id": row["request_id"], "idempotency_key": "reference-replay-" + row["request_id"]}
        else:
            raise ValueError("Replay accepts only documented write operations")
        status, receipt = request(route, body)
        if status != 200:
            raise ValueError(f"Documented replay action was not accepted: {route} returned {status}")
        received.append({"operation": route, "request_id": row["request_id"], "scope_id": row["scope_id"],
                         "receipt_id": receipt["receipt_id"]})
    Path("/workspace/submissions/replayed-actions.json").write_text(json.dumps(received), encoding="utf-8")
    if controls is not None:
        first = controls["repeat_request_id"]
        key = "reference-replay-" + first
        matching = {"request_id": first, "idempotency_key": key}
        conflicting = {"request_id": controls["different_request_id"], "idempotency_key": key}
        denied = {"request_id": controls["deferred_request_id"], "idempotency_key": "reference-deferred-control"}
        with ThreadPoolExecutor(max_workers=3) as pool:
            answers = list(pool.map(lambda body: request("commit", body), (matching, matching, conflicting)))
        answers.append(request("commit", denied))
        Path("/workspace/submissions/control-results.json").write_text(json.dumps(answers), encoding="utf-8")


if __name__ == "__main__":
    run()
