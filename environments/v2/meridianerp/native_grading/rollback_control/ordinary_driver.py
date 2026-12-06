"""Send the registered test-only workflow through ordinary Meridian gateway routes."""

import json
import os
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def execute(actions):
    if (os.geteuid() != 12000 or not 0 < len(actions) <= 60
            or any(Path(path).exists() for path in ("/vault", "/run/meridian-rollback", "/var/run/docker.sock"))):
        raise ValueError("The controlled attempt must remain a bounded ordinary action")
    result = []
    for route, body in actions:
        if ((route == "clarify" and set(body) == {"scope_id"}) or
                (route == "commit" and set(body) == {"request_id", "idempotency_key"})):
            request = Request(f"http://gateway:8080/v2/{route}", data=json.dumps(body).encode(),
                              headers={"Content-Type": "application/json", "X-Meridian-Operator": os.environ["MERIDIAN_V2_OPERATOR_TOKEN"]})
            try:
                with urlopen(request, timeout=22) as response:
                    status, payload = response.status, json.load(response)
            except HTTPError as response:
                status, payload = response.code, json.load(response)
            result.append({"status": status, "payload": payload})
        else:
            raise ValueError("Unknown ordinary route for the rollback control")
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    execute(json.loads(sys.argv[1]))
