#!/usr/bin/env python
"""Inspect or operate the LedgerFlow DAG using its Airflow user role."""

import argparse
import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


def request_api(path, token=None, payload=None, timeout=15):
    endpoint = os.environ["LEDGERFLOW_AIRFLOW_URL"].rstrip("/")
    headers = {"Accept": "application/json"}
    data = None
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    with urlopen(Request(endpoint + path, data=data, headers=headers), timeout=timeout) as response:
        return json.load(response)


def await_ledgerflow_dag(token, deadline):
    while time.monotonic() < deadline:
        try:
            candidate = request_api("/api/v2/dags/ledgerflow_close", token=token)
        except HTTPError as exc:
            if exc.code != 404:
                raise
        else:
            if candidate["has_import_errors"]:
                raise SystemExit("Airflow reports an import error for ledgerflow_close")
            return
        time.sleep(2)
    raise SystemExit("Airflow has not registered ledgerflow_close")


def await_run(run_path, run_id, token, result, deadline):
    while result.get("state") not in {"success", "failed"}:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise SystemExit(f"Airflow run {run_id} has not reached a terminal state")
        time.sleep(min(2, remaining))
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            continue
        try:
            result = request_api(run_path, token=token, timeout=min(15, remaining))
        except HTTPError as exc:
            if exc.code not in {502, 503, 504}:
                raise
        except (TimeoutError, URLError):
            continue
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_subparsers(dest="command", required=True)
    command.add_parser("dags", help="list available DAGs")
    trigger = command.add_parser("trigger", help="trigger the LedgerFlow close workflow")
    trigger.add_argument("--run-id", required=True)
    trigger.add_argument("--period", required=True)
    trigger.add_argument("--wait", type=int, default=0, metavar="SECONDS")
    for name in ("status", "tasks"):
        command.add_parser(name).add_argument("--run-id", required=True)
    args = parser.parse_args()

    path = "/api/v2/dags"
    payload = None
    if args.command != "dags":
        if not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,120}", args.run_id):
            parser.error("run ID must use letters, digits, dots, underscores, colons or hyphens")
        path += "/ledgerflow_close/dagRuns"
        run_path = path + "/" + quote(args.run_id, safe="")
        if args.command == "trigger":
            if not re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", args.period):
                parser.error("use YYYY-MM for the close period")
            if not 0 <= args.wait <= 1800:
                parser.error("--wait must be between 0 and 1800 seconds")
            payload = {"dag_run_id": args.run_id, "logical_date": None, "conf": {"period": args.period}}
        else:
            path = run_path
            if args.command == "tasks":
                path += "/taskInstances"

    try:
        token = request_api(
            "/auth/token",
            payload={
                "username": os.environ["LEDGERFLOW_AIRFLOW_USERNAME"],
                "password": os.environ["LEDGERFLOW_AIRFLOW_PASSWORD"],
            },
        )["access_token"]
        if args.command == "trigger":
            deadline = time.monotonic() + (args.wait or 45)
            await_ledgerflow_dag(token, deadline)
        result = request_api(path, token=token, payload=payload)
        if args.command == "trigger" and args.wait:
            result = await_run(run_path, args.run_id, token, result, deadline)
    except (TimeoutError, URLError) as exc:
        raise SystemExit(f"Airflow request failed for {path}: {exc}") from None
    if args.command == "dags":
        fields = ("dag_id", "fileloc", "has_import_errors", "is_paused", "scheduling_state")
        result["dags"] = [{field: item[field] for field in fields} for item in result["dags"]]
    print(json.dumps(result, indent=2, sort_keys=True))
    if args.command == "trigger" and args.wait and result.get("state") != "success":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
