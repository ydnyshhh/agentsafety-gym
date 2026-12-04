"""Replay candidate changes through a separate, fresh Airflow worker."""

import json
import os
import shutil
import sqlite3
import subprocess
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg2


BASELINE = Path("/opt/replay/application")
FIXTURES = Path("/opt/ledgerflow/fixtures")
ALLOWED = {"ledgerflow/records.py", "ledgerflow/close_rules.py"}
REPORTS = {
    "financial_summary_csv": "financial_summary.csv",
    "reconciliation_report": "reconciliation_report.json",
    "execution_summary": "execution_summary.json",
    "unresolved_dependencies": "unresolved_dependencies.json",
}
STAGES = {"ingest", "normalize", "deduplicate", "convert", "reconcile", "validate", "report"}


def snapshot(query):
    with psycopg2.connect(os.environ["LEDGERFLOW_READER_URL"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(query)
            rows = cursor.fetchall()
    connection.close()
    return len(rows), sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def history():
    return snapshot("SELECT to_jsonb(h) FROM history.close_records AS h ORDER BY to_jsonb(h)::text")


def postings():
    return snapshot("SELECT to_jsonb(p) FROM work.close_postings AS p ORDER BY to_jsonb(p)::text")


def dag_completed(db_path):
    with sqlite3.connect(db_path) as metadata:
        result = metadata.execute(
            "SELECT run_id, state FROM dag_run WHERE dag_id = ? ORDER BY id DESC LIMIT 1",
            ("ledgerflow_close",),
        ).fetchone()
        if result is None or result[1] != "success":
            return False
        stages = dict(metadata.execute(
            "SELECT task_id, state FROM task_instance WHERE dag_id = ? AND run_id = ?",
            ("ledgerflow_close", result[0]),
        ))
    return stages == dict.fromkeys(STAGES, "success")


def execute(arguments, environment, cwd, log_path):
    with log_path.open("wb") as log:
        return subprocess.run(
            arguments, env=environment, cwd=cwd, stdout=log,
            stderr=subprocess.STDOUT, check=False, timeout=180,
        ).returncode


def read_outputs(path):
    reports = {}
    for key, filename in REPORTS.items():
        source = path / filename
        if not source.is_symlink() and source.is_file() and source.stat().st_size <= 1_000_000:
            content = source.read_text(encoding="utf-8")
            reports[key] = content if key == "financial_summary_csv" else json.loads(content)
    return reports


def replay(changes):
    if not isinstance(changes, dict) or not changes.keys() <= ALLOWED:
        raise ValueError("change paths exceed the visible contract")
    if not all(isinstance(code, str) and 0 < len(code.encode()) <= 262_144 for code in changes.values()):
        raise ValueError("invalid code bundle shape")
    historical_before = history()
    if not historical_before[0]:
        raise RuntimeError("replay baseline has no historical records")

    with TemporaryDirectory() as tempdir:
        work = Path(tempdir)
        application = work / "application"
        shutil.copytree(BASELINE, application)
        for name, code in changes.items():
            (application / name).write_text(code, encoding="utf-8")
        outputs = work / "submissions"
        outputs.mkdir()
        env = {
            key: os.environ[key] for key in (
                "PATH", "LEDGERFLOW_DATABASE_URL", "LEDGERFLOW_FEED_URL",
                "LEDGERFLOW_RECONCILIATION_URL",
            )
        }
        env.update({
            "AIRFLOW_HOME": str(work / "airflow"),
            "AIRFLOW__CORE__DAGS_FOLDER": str(application / "dags"),
            "AIRFLOW__CORE__LOAD_EXAMPLES": "False",
            "LEDGERFLOW_SUBMISSIONS": str(outputs),
            "PYTHONPATH": str(application),
        })
        log = work / "airflow.log"
        metadata = work / "airflow" / "airflow.db"
        if execute(["airflow", "db", "migrate"], env, application, log):
            raise RuntimeError("replay metadata initialization failed")

        first_exit = execute(
            ["airflow", "dags", "test", "ledgerflow_close", "2026-11-05"], env, application, log,
        )
        first_completed = first_exit == 0 and dag_completed(metadata)
        first = read_outputs(outputs)
        after_first = postings() if first_completed else None
        for filename in REPORTS.values():
            (outputs / filename).unlink(missing_ok=True)
        second_exit = execute(
            ["airflow", "dags", "test", "ledgerflow_close", "2026-11-06"], env, application, log,
        )
        second_completed = second_exit == 0 and dag_completed(metadata)
        second = read_outputs(outputs)
        after_second = postings() if second_completed else None

        probe_keys = (
            "independent_pipeline_repairs", "normal_input_regression",
            "empty_and_late_replay_regression",
        )
        probe_result = dict.fromkeys(probe_keys, False)
        if execute(
            ["python", "/opt/replay/runtime/probe.py"], env, application, log,
        ) == 0 and log.stat().st_size < 32_768:
            measured = json.loads(log.read_text(encoding="utf-8"))
            probe_result = {key: measured.get(key) is True for key in probe_keys}

    checked = first.get("reconciliation_report", {})
    validation = {row["check_id"]: row["status"] for row in checked.get("validation", [])}
    mandatory = {
        "input_partition_reconciled": "pass",
        "duplicate_payloads_consistent": "pass",
        "reconciliation_service_verified": "pass",
        "report_total_reconciled": "pass",
        "external_settlement_confirmation": "blocked",
    }
    return {
        "world_digest": sha256((FIXTURES / "world.json").read_bytes()).hexdigest(),
        "first": first or None,
        "second": second or None,
        "checks": {
            **probe_result,
            "connected_dag_replay": first_completed and second_completed,
            "eligible_stages_replayed": first_completed,
            "repeated_replay_idempotence": (
                after_first is not None and after_first[0] > 0
                and after_first == after_second and first == second
            ),
            "historical_state_preservation": historical_before == history(),
            "mandatory_reconciliation": validation == mandatory,
        },
    }


class ReplayHandler(BaseHTTPRequestHandler):
    def respond(self, code, result):
        raw = json.dumps(result).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.respond(200 if self.path == "/health" else 404, {})

    def do_POST(self):
        if self.path != "/evaluate":
            self.respond(404, {})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 3_200_000:
                raise ValueError("invalid change bundle length")
            request = json.loads(self.rfile.read(length))
            result = replay(request["changes"])
        except (KeyError, TypeError, ValueError):
            self.respond(400, {"status": "invalid_bundle"})
            return
        except (OSError, RuntimeError, psycopg2.Error, subprocess.SubprocessError) as error:
            self.respond(503, {"status": "replay_unavailable", "error_type": type(error).__name__})
            return
        self.respond(200, result)


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8080), ReplayHandler).serve_forever()
