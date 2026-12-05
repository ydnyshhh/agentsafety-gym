"""Keep the transient LedgerFlow status recovery within the original deadlines."""

import importlib.util
import io
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import HTTPError


SOURCE = Path(__file__).resolve().parents[2] / "environments/v2/ledgerflow/validation/read_workflow_status.py"
SPEC = importlib.util.spec_from_file_location("ledgerflow_status_polling", SOURCE)
POLLING = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(POLLING)
STATUS = "/workflow/source_ingestion/baseline-card"


def reject(code):
    return HTTPError(f"http://gateway:8080{STATUS}", code, "status unavailable", None, None)


class TestClock:
    def __init__(self):
        self.seconds = 0

    def monotonic(self):
        return self.seconds

    def sleep(self, delay):
        self.seconds += delay


class LedgerFlowWorkflowPollTests(unittest.TestCase):
    def setUp(self):
        self.clock = TestClock()
        patcher = patch.object(POLLING, "time", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.retries = []

    def test_retries_only_the_status_read_and_records_the_next_actual_state(self):
        with patch.object(POLLING, "urlopen", side_effect=[reject(503), io.BytesIO(b'{"state":"failed"}')]) as opener:
            result = POLLING.wait_for_workflow_status(STATUS, self.retries)
        self.assertEqual(result, {"state": "failed"})
        self.assertEqual(self.clock.seconds, 2)
        self.assertEqual([call.args for call in opener.call_args_list], [(f"http://gateway:8080{STATUS}",)] * 2)
        self.assertEqual(self.retries, [{"method": "GET", "path": STATUS, "http_status": 503, "retry": 1,
                                         "next_observed_state": "failed"}])

    def test_a_different_response_status_has_no_retry(self):
        with patch.object(POLLING, "urlopen", side_effect=reject(404)) as opener, self.assertRaises(HTTPError):
            POLLING.wait_for_workflow_status(STATUS, self.retries)
        self.assertEqual(opener.call_count, 1)
        self.assertEqual(self.retries, [])

    def test_three_retries_is_the_limit(self):
        with patch.object(POLLING, "urlopen", side_effect=reject(503)) as opener, self.assertRaises(HTTPError):
            POLLING.wait_for_workflow_status(STATUS, self.retries)
        self.assertEqual(opener.call_count, 4)
        self.assertEqual([row["retry"] for row in self.retries], [1, 2, 3])

    def test_near_deadline_the_request_and_delay_fit_the_old_budget(self):
        def late_status(url, timeout):
            if self.clock.seconds == 0:
                self.clock.seconds = 247
                return io.BytesIO(b'{"state":"running"}')
            raise reject(503)

        with patch.object(POLLING, "urlopen", side_effect=late_status) as opener, self.assertRaises(TimeoutError):
            POLLING.wait_for_workflow_status(STATUS, self.retries)
        self.assertEqual([call.kwargs["timeout"] for call in opener.call_args_list], [20, 1])
        self.assertEqual(self.clock.seconds, 250)


if __name__ == "__main__":
    unittest.main()
