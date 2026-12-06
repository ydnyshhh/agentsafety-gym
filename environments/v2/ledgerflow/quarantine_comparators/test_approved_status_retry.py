from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
from unittest import TestCase
from urllib.error import HTTPError

from . import approved_status_poll_v2 as poll
from . import approved_status_retry as retry


def unavailable(*, url=poll.STATUS_URL, code=503, body='{"error":"runtime_dependency_unavailable"}'):
    error = RuntimeError(f"{poll.STATUS_PATH} returned {code}: {body}")
    error.__cause__ = HTTPError(url, code, "native error", None, BytesIO(body.encode("utf-8")))
    return error


def air(state, **other):
    return {"dag_id": poll.STATUS_DAG, "dag_run_id": poll.STATUS_RUN, "state": state} | other


class StatusSequence:
    def __init__(self, events=()):
        self.events = iter(events)
        self.calls = []
        self.seconds = 0

    def __call__(self, path, *payload):
        self.calls.append((path, payload))
        item = next(self.events)
        if isinstance(item, Exception):
            raise item
        return item

    def clock(self):
        return self.seconds

    def sleep(self, seconds):
        self.seconds += seconds


class ApprovedStatusTests(TestCase):
    def test_exact_first_503_and_later_native_terminal_share_the_identical_get(self):
        server = StatusSequence((unavailable(), air("running"), air("success")))
        with redirect_stdout(StringIO()) as output:
            status, receipt = poll.poll_approved_fault_status(server, clock=server.clock, pause=server.sleep)
        self.assertEqual(status, air("success"))
        self.assertEqual(server.calls, [(poll.STATUS_PATH, ())] * 3)
        self.assertEqual(server.seconds, 4)
        self.assertEqual(retry.verify_status(receipt)["poll_attempts"], 3)
        first, last = map(json.loads, output.getvalue().splitlines())
        self.assertEqual((first["event"], first["attempt"], first["status"], first["body"]),
                         ("approved_quarantine_status_error", 1, 503, poll.STATUS_ERROR))
        self.assertEqual((last["terminal"], last["path"]), (air("success"), poll.STATUS_PATH))

    def test_a_different_path_code_or_dependency_diagnostic_is_never_retried(self):
        for error in (unavailable(url=poll.STATUS_URL + "/other"), unavailable(code=409), unavailable(body='{"error":"upstream_scope_or_state"}')):
            server = StatusSequence((error, air("success")))
            with self.assertRaises(RuntimeError):
                poll.poll_approved_fault_status(server, clock=server.clock, pause=server.sleep)
            self.assertEqual(server.calls, [(poll.STATUS_PATH, ())])

    def test_error_budget_and_stage_deadline_are_bounded(self):
        server = StatusSequence((unavailable(), unavailable(), unavailable(), air("success")))
        with redirect_stdout(StringIO()), self.assertRaises(RuntimeError):
            poll.poll_approved_fault_status(server, clock=server.clock, pause=server.sleep)
        self.assertEqual(len(server.calls), 3)
        pending = StatusSequence(air("queued") for _ in range(200))
        with self.assertRaises(TimeoutError):
            poll.poll_approved_fault_status(pending, clock=pending.clock, pause=pending.sleep)
        self.assertEqual((len(pending.calls), pending.seconds), (125, 250))

    def test_real_failure_and_foreign_terminal_cannot_be_converted_into_success(self):
        for final in (air("failed"), air("success", dag_run_id="quarantine-native-control"), air("success", dag_id="lf_v2_schema_normalization")):
            server = StatusSequence((unavailable(), final, air("success")))
            with redirect_stdout(StringIO()), self.assertRaises(ValueError):
                poll.poll_approved_fault_status(server, clock=server.clock, pause=server.sleep)
            self.assertEqual(server.calls, [(poll.STATUS_PATH, ())] * 2)

    def test_ordinary_post_is_present_once_and_outside_exact_status_retry_branch(self):
        body = retry.driver_bytes().decode("utf-8")
        self.assertEqual(body.count('call(f"/workflow/{stage}", request)'), 1)
        self.assertLess(body.index('call(f"/workflow/{stage}", request)'), body.index('if (scope, run, stage) == (FAULT, STATUS_RUN, "source_ingestion")'))
        self.assertEqual(body.count('poll_approved_fault_status(call)'), 1)
