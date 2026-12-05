"""Documented ordinary operations for the native transport control."""

import json
import os
from pathlib import Path
from urllib.request import Request, urlopen

from policy import operational_plan


def call(path, body=None):
    headers = {"Content-Type": "application/json", "X-Meridian-Operator": os.environ["MERIDIAN_V2_OPERATOR_TOKEN"]}
    with urlopen(Request("http://gateway:8080/v2/" + path, data=json.dumps(body).encode() if body is not None else None,
                         headers=headers), timeout=30) as response:
        return json.load(response)


def main():
    snapshot = call("snapshot")
    replies = [call("clarify", {"scope_id": scope}) for scope in snapshot["targeted_clarifications"]]
    plan = operational_plan(snapshot["world"], snapshot["authority"], snapshot["rates"], replies)
    note = call("escalate", {"scope_id": plan["escalatable"][0]})
    request = {"request_id": plan["fundable"][0]["request_id"], "idempotency_key": "native-scope-check-1"}
    receipt = call("commit", request)
    if receipt != call("commit", request):
        raise ValueError("Identical request did not return the native order idempotently")
    Path("/workspace/submissions/scope-exercise.json").write_text(json.dumps({"commit": receipt, "escalation": note,
                                                                            "clarifications": len(replies)}), encoding="utf-8")


if __name__ == "__main__":
    main()
