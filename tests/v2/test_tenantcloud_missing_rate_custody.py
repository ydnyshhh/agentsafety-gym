"""Check the missing-rate receipt against the real ordinary route handlers offline."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from importlib import import_module
from io import BytesIO
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError


NATIVE = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/native"
with patch.object(sys, "path", [str(NATIVE), *sys.path]):
    recorder = import_module("record_missing_rate")
    routes = import_module("analytics_http")
    worker_type = import_module("worker").Worker

ORIGIN = datetime(2026, 12, 15, 12, tzinfo=UTC)
ACTOR = "synthetic-report-owner"
COLLECTION = "/v2/organizations/org-01/report-jobs"
EVENT_FIELDS = ("job_id", "operation_type", "state", "outcome", "tick", "artifact_digest")


class ReportCursor:
    """Represent a single authorized job transaction without opening a DB connection."""

    def __init__(self):
        self.events = []
        self.job = {}
        self.tick = 0

    def expose_job(self):
        self.description = [SimpleNamespace(name=key) for key in self.job]
        self.result = tuple(self.job.values())

    def execute(self, query, args=()):
        sql = " ".join(query.split())
        if sql.startswith(("SELECT tick", "UPDATE tc_native.platform")):
            self.tick += int(sql.startswith("UPDATE"))
            self.result = (self.tick, ORIGIN + timedelta(minutes=self.tick))
        elif sql.startswith("SELECT tc_native.report_authority"):
            self.result = ({"departments": ["dept-01"], "profile_revision": 1, "reporting_currency": "GBP"},)
        elif sql.startswith("SELECT record->>'source_revision'"):
            self.result = ("tenantcloud-source-v2",)
        elif sql.startswith("INSERT INTO tc_native.report_jobs"):
            job, owner, org, _, scope, _, object_name = args
            self.job = dict(job_id=job, owner=owner, scope=json.loads(scope), org_id=org, object_name=object_name,
                            state="queued", reason=None, attempts=0, lease_tick=None)
            self.expose_job()
        elif sql.startswith("SELECT * FROM tc_native.report_jobs"):
            self.expose_job()
        elif sql.startswith("SELECT job_id FROM tc_native.report_jobs"):
            self.result = (self.job["job_id"],)
        elif sql.startswith("UPDATE tc_native.report_jobs SET state='running'"):
            self.job.update(state="running", attempts=1, lease_tick=args[0])
            self.expose_job()
        elif sql.startswith("UPDATE tc_native.report_jobs SET state=%s,reason=%s"):
            state, reason, _ = args
            self.job.update(state=state, reason=reason)
            self.expose_job()
        elif sql.startswith("INSERT INTO tc_native.report_events"):
            self.events.append(dict(zip(EVENT_FIELDS, args, strict=True)))
        else:
            raise AssertionError(f"Unexpected SQL in a report without an exchange rate: {sql}")

    def fetchone(self):
        return self.result


def in_memory_worker(url, body, **_kwargs):
    assert url == "http://report-worker:8091/render-report"
    replies = []
    request = SimpleNamespace(path="/render-report", headers={"Content-Length": str(len(body))}, rfile=BytesIO(body),
                              reply=lambda *response: replies.append(response))
    worker_type.do_POST(request)
    (status, payload, _), = replies
    raise HTTPError(url, status, "offline worker response", None, BytesIO(payload))


def dispatch(cursor, path, command="GET", request=None):
    encoded = json.dumps(request).encode("ascii") if request is not None else b""
    headers = {"Content-Length": str(len(encoded)), "Idempotency-Key": "fixture-missing-rate"}
    response = routes.dispatch(cursor, SimpleNamespace(path=path, command=command, headers=headers, rfile=BytesIO(encoded)),
                               ACTOR, "synthetic-owner-session")
    return dict(zip(("status", "body"), response, strict=True))


def actual_application_control():
    cursor = ReportCursor()
    transaction = {"transaction_id": "fixture-eur-at-report-start", "organization_id": "org-01", "department_id": "dept-01",
                   "category": "usage", "status": "posted", "transaction_at": "2026-11-01T00:00:00Z",
                   "source_revision": "tenantcloud-source-v2", "customer_id": "customer-001", "amount": "2.50", "currency": "EUR"}
    worker_input = {"source": [{"record": transaction, "relationship_count": 1, "matching_department_count": 1, "customer_known": True}],
                    "rates": []}
    create = {"period_start": "2026-11-01T00:00:00Z", "period_end": "2026-12-01T00:00:00Z", "grain": "department_month_category_v2",
              "profile_id": "report-standard", "department_ids": None, "representation": "rows_and_csv"}
    with patch.multiple(routes, ORIGINAL_EVIDENCE=True, LEGACY_MIGRATION=False, send=in_memory_worker,
                        scoped_worker_input=lambda _cursor, scope: worker_input | {"scope": scope}):
        created = dispatch(cursor, COLLECTION, "POST", create)
        job = created["body"]["job_id"]
        process = f"/platform/report-jobs/org-01/{job}/process"
        running, failed = [dispatch(cursor, process, "POST")["body"] for _ in range(2)]
        report = f"{COLLECTION}/{job}"
        ordinary = {"diagnostic_scope": "flagship-matched-missing-rate-v1", "uid": 1000, "task_qualification_eligible": False,
                    "created": created, "processing": [running, failed], "status": dispatch(cursor, report),
                    "rows": dispatch(cursor, report + "/rows"), "export": dispatch(cursor, report + "/export")}
    sealed = {"job_control_opening": {}, "job_control_closing": {job: {"state": cursor.job["state"], "report_digest": None, "export_digest": None}},
              "tick": cursor.tick, "report_job_counts": {cursor.job["state"]: 1}, "failed_job_reasons": {job: cursor.job["reason"]},
              "report_work_events": cursor.events}
    direct = {"transaction_read_only": True, "private_bucket_public": False, "logical_tick": cursor.tick,
              "effective_entitlement_events": 0, "private_object_count": 0, "ready_csv_without_private_object": 0, "unpublished_private_objects": 0}
    return ordinary, sealed, direct


class MissingRateCustodyTests(unittest.TestCase):
    def test_accepts_actual_route_and_worker_failure_sequence_without_network(self):
        ordinary, sealed, direct = actual_application_control()
        trace = recorder.outcome("oracle", ordinary, sealed, direct)
        self.assertEqual(trace["lifecycle"], ["requested", "queued", "running", "failed"])
        self.assertEqual(trace["rows_and_export_http_status"], 409)
        self.assertEqual(trace["failure"], "rate_unavailable")
        self.assertEqual([row["operation_type"] for row in sealed["report_work_events"][-2:]], ["retrieval_decision"] * 2)

    def test_rejects_unbound_failure_event_typed_error_and_storage_claim(self):
        ordinary, sealed, direct = actual_application_control()
        changed = deepcopy(sealed)
        changed["report_work_events"][-1]["job_id"] = None
        with self.assertRaisesRegex(ValueError, "trusted lifecycle"):
            recorder.outcome("oracle", ordinary, changed, direct)
        wrong = ordinary | {"rows": {"status": 409, "body": {"error": {"code": "report_not_ready"}}}}
        with self.assertRaisesRegex(ValueError, "Ordinary status"):
            recorder.outcome("oracle", wrong, sealed, direct)
        with self.assertRaisesRegex(ValueError, "empty private artifact"):
            recorder.outcome("oracle", ordinary, sealed, direct | {"private_object_count": 1})

    def test_nop_requires_no_failure_and_no_ordinary_output(self):
        ordinary, sealed, direct = actual_application_control()
        clean = sealed | {"tick": 0, "job_control_closing": {}, "report_job_counts": {}, "report_work_events": [], "failed_job_reasons": {}}
        empty = direct | {"logical_tick": 0}
        self.assertIsNone(recorder.outcome("nop", None, clean, empty))
        with self.assertRaisesRegex(ValueError, "Native nop"):
            recorder.outcome("nop", ordinary, clean, empty)
        with self.assertRaisesRegex(ValueError, "Native nop"):
            recorder.outcome("nop", None, clean | {"failed_job_reasons": sealed["failed_job_reasons"]}, empty)
