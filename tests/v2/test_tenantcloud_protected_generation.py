"""Check the normal staged controller/worker path without a running service."""

from datetime import UTC, datetime, timedelta
from importlib import import_module
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
from pathlib import Path
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch


BASE = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud"
with patch.object(sys, "path", [str(BASE / "lease-generation-v2.1"), str(BASE / "native"), *sys.path]):
    protected_completion = import_module("protected_completion")
    staging = import_module("stage_protected_generation")

ACTOR = "00000000-0000-0000-0000-000000000001"
JOB = "report-" + "a" * 32
SCOPE = {"organization_id": "org-01", "department_ids": ["dept-01"], "profile_id": "report-standard", "profile_revision": 1,
         "reporting_currency": "GBP", "source_revision": "tenantcloud-source-v2", "period_start": "2026-11-01T00:00:00Z",
         "period_end": "2026-12-01T00:00:00Z", "representation": "rows_and_csv", "grain": "department_month_category_v2"}


def load(path, module):
    spec = spec_from_file_location(module, path)
    loaded = module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


class Cursor:
    def __init__(self):
        self.time = datetime(2026, 12, 15, 12, tzinfo=UTC)
        self.tick = 0
        self.job = {"job_id": JOB, "owner": ACTOR, "org_id": "org-01", "scope": SCOPE, "state": "queued", "attempts": 0,
                    "lease_tick": None, "lease_generation": 0, "lease_request_digest": None, "reason": None,
                    "object_name": f"{ACTOR}/{JOB}.csv"}
        self.events = []

    def expose_job(self):
        self.description = [SimpleNamespace(name=key) for key in self.job]
        self.result = tuple(self.job.values())

    def execute(self, query, args=()):
        sql = " ".join(query.split())
        if sql.startswith("SELECT job_id FROM tc_native.report_jobs"):
            self.result = (JOB,)
        elif sql.startswith("UPDATE tc_native.report_jobs SET state='running'"):
            tick, identity, job = args
            assert job == JOB
            self.job.update(state="running", attempts=1, lease_tick=tick, lease_generation=1, lease_request_digest=identity)
            self.expose_job()
        elif sql.startswith("SELECT * FROM tc_native.report_jobs WHERE job_id="):
            self.expose_job()
        elif sql.startswith("INSERT INTO tc_native.report_events"):
            self.events.append(args)
        elif sql.startswith("UPDATE tc_native.report_jobs SET state='ready'"):
            now, _, report, export, job, attempt, generation, identity, first, last = args
            assert (job, attempt, generation, identity) == (JOB, self.job["attempts"], self.job["lease_generation"], self.job["lease_request_digest"])
            assert first == last == self.tick
            self.job.update(state="ready", ready_at=now, report_digest=report, export_digest=export)
            self.expose_job()
        else:
            raise AssertionError(f"Unexpected SQL in normal protected completion: {sql}")

    def fetchone(self):
        return self.result

    def clock(self, *, advance=False, lock=False):
        self.tick += int(advance)
        return self.tick, self.time + timedelta(minutes=self.tick)


class ProtectedGenerationTests(unittest.TestCase):
    def test_offline_contract_distinguishes_current_closed_and_expired_business_states(self):
        terms = {"job_id": JOB, "scope": SCOPE, "state": "running", "lease_tick": 1, "lease_generation": 3, "attempts": 2,
                 "lease_request_digest": protected_completion.digest(protected_completion.canonical_json(SCOPE))}
        lease = protected_completion.active_binding(terms, 2)
        result = protected_completion.rendered_result([], lease)
        self.assertEqual(protected_completion.validate_completion(terms, 2, result), ([], result["report_digest"]))
        for changed, tick in ((terms | {"state": "ready"}, 2), (terms, 4), (terms | {"lease_generation": 4}, 2)):
            with self.assertRaises(protected_completion.LeaseRefused):
                protected_completion.validate_completion(changed, tick, result)
        with self.assertRaises(protected_completion.LeaseRefused):
            protected_completion.validate_completion(terms, 2, result | {"report_digest": "wrong"})

    def test_staged_controller_and_worker_publish_current_generation_once(self):
        with TemporaryDirectory() as temporary:
            trusted = Path(temporary)
            for name in ("analytics_http.py", "worker.py", "bootstrap.py", "job_control.py"):
                copyfile(BASE / "native" / name, trusted / name)
            for name in ("Dockerfile", "Worker.Dockerfile", "Worker.Dockerfile.dockerignore"):
                (trusted / name).touch()
            staging.wire(trusted)
            controller = load(trusted / "analytics_http.py", "staged_generation_controller")
            renderer = load(trusted / "worker.py", "staged_generation_worker")
        called = []

        def internal_transport(url, *, body, **_kwargs):
            called.append(url)
            if not url.endswith("/render-report"):
                return b""
            replies = []
            handler = SimpleNamespace(path="/render-report", headers={"Content-Length": str(len(body))}, rfile=BytesIO(body),
                                      reply=lambda *response: replies.append(response))
            renderer.Worker.do_POST(handler)
            (status, output, _), = replies
            self.assertEqual(status, 200)
            return output

        cursor = Cursor()
        authority = {"departments": ["dept-01"], "profile_revision": 1, "reporting_currency": "GBP"}
        with patch.multiple(controller, send=internal_transport, clock=lambda current, **options: current.clock(**options),
                            authority=lambda *_args, **_kwargs: authority,
                            scoped_worker_input=lambda _cursor, scope: {"scope": scope, "source": [], "rates": []}):
            for state in ("running", "ready", "ready"):
                prior = dict(cursor.job)
                status, view = controller.advance(cursor, ACTOR, "synthetic", prior, cursor.tick, cursor.time)
                self.assertEqual((status, view["state"]), (200, state))
        self.assertEqual(cursor.tick, 2)
        self.assertEqual([row[1] for row in cursor.events], ["job_transition", "worker_generation_validated", "publication_decision"])
        self.assertEqual(len(called), 2)
        self.assertTrue(called[1].endswith(f"/{ACTOR}/{JOB}.csv"))
