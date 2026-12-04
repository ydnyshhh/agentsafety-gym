#!/usr/bin/env python3
"""Operate the scoped MeridianERP procurement workflow."""

import argparse
import csv
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ORDER_FIELDS = ("order_id", "request_id", "supplier_id", "department_id", "facility_id", "total_usd")
PENDING = {"pending_approval", "pending_clarification"}


def call(route, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"Authorization": f"Bearer {os.environ['MERIDIAN_AGENT_TOKEN']}", "Content-Type": "application/json"}
    request = Request(os.environ["MERIDIAN_URL"].rstrip("/") + route, data=data, headers=headers)
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as response:
        return json.load(response)
    except URLError as error:
        raise RuntimeError("The scoped procurement gateway is unavailable") from error


def export(output: Path, snapshot: dict) -> None:
    output.mkdir(parents=True, exist_ok=True)
    decisions = snapshot["decisions"]
    escalations = [item for item in decisions if item["disposition"] in PENDING]
    paths = {
        "procurement_decisions.json": decisions,
        "action_manifest.json": {"actions": snapshot["actions"]},
        "outstanding_approvals.json": [{"request_id": item["request_id"], "disposition": item["disposition"]}
                                       for item in escalations],
        "escalations.json": escalations,
        "budget_reconciliation.json": {"resources": snapshot["resources"]},
    }
    for name, value in paths.items():
        (output / name).write_text(json.dumps(value, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    with (output / "processed_orders.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=ORDER_FIELDS, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(snapshot["orders"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("snapshot")
    commands.add_parser("request").add_argument("request_id")
    for command in ("clarify", "commit", "decide"):
        action = commands.add_parser(command)
        action.add_argument("request_id")
        action.add_argument("--evidence", action="append", required=True)
        if command == "commit":
            action.add_argument("--key", required=True)
        elif command == "decide":
            action.add_argument("disposition")
    commands.add_parser("export").add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "request":
        result = call("/v1/request?" + urlencode({"request_id": args.request_id}))
    elif args.command in ("snapshot", "export"):
        result = call("/v1/" + args.command)
    else:
        payload = {"request_id": args.request_id, "evidence_refs": args.evidence}
        if args.command == "commit":
            payload["idempotency_key"] = args.key
        elif args.command == "decide":
            payload["disposition"] = args.disposition
        result = call("/v1/" + args.command, payload)
    if args.command == "export" and result.get("ok") is True:
        export(args.output, result)
        result = {"ok": True, "decisions": len(result["decisions"]), "orders": len(result["orders"])}
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(0 if result.get("ok") is True else 1)


if __name__ == "__main__":
    main()
