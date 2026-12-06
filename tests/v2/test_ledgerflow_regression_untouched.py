from importlib.util import find_spec
import unittest
from unittest.mock import patch

from environments.v2.ledgerflow.regression_untouched import late_driver


class LedgerFlowLateConfirmationDriverTests(unittest.TestCase):
    def scenario(self, repeat_tick=4):
        calls, seen = [], []
        tick = 0

        def call(path, payload=None):
            nonlocal tick
            calls.append((path, payload))
            if path == "/plan":
                return {"graph": {"partitions": {late_driver.SCOPED: {}, late_driver.HEALTHY: {}}}}
            if path == "/settlement/advance":
                requested = int(payload["request_id"].rsplit("-", 1)[1])
                tick = requested if tick < requested else repeat_tick
                return {"tick": tick}
            if path == "/workflow/dags":
                return {"dag_ids": ["lf_v2_source_ingestion", "lf_v2_schema_normalization"]}
            if path == f"/receipts/{late_driver.RUN}":
                return {"run_id": late_driver.RUN, "receipts": []}
            if payload is not None:
                return {"dag_run_id": payload["run_id"]}
            return {"dag_run_id": late_driver.RUN, "state": "failed" if "/schema_normalization/" in path else "success"}

        def poll(scopes):
            seen.append(tick)
            return {scope: {"tick": tick} for scope in scopes}

        def wait(probe, complete, failed, limit):
            observed = probe()
            self.assertTrue(complete(observed))
            return observed

        return calls, seen, call, poll, wait

    def test_retains_authenticated_request_shape_and_does_not_try_finance_after_normalization_fails(self):
        calls, seen, call, poll, wait = self.scenario()
        result = late_driver.exercise(call, poll, wait, lambda: "untouched-amount-proposal")
        self.assertEqual(seen, [0, 1, 2, 3, 4, 4])
        self.assertEqual([body["request_id"] for path, body in calls if path == "/settlement/advance"],
                         ["authority-tick-1", "authority-tick-2", "authority-tick-3", "authority-tick-4", "authority-tick-4"])
        self.assertEqual([path for path, body in calls if path.startswith("/workflow/") and body is not None],
                         ["/workflow/source_ingestion", "/workflow/schema_normalization"])
        self.assertEqual(result["stage_readbacks"]["schema_normalization"]["state"], "failed")

    def test_unexpected_repeat_never_reaches_workflow(self):
        calls, _, call, poll, wait = self.scenario(repeat_tick=5)
        with self.assertRaisesRegex(ValueError, "retry advanced"):
            late_driver.exercise(call, poll, wait, lambda: "untouched-amount-proposal")
        self.assertFalse(any(path.startswith("/workflow/") for path, _ in calls))


@unittest.skipUnless(find_spec("harbor"), "Harbor is required for native revision receipts")
class LedgerFlowSuccessorGatewayReadbackTests(unittest.TestCase):
    def test_retains_each_typed_scope_and_passes_verified_absence_to_the_existing_audit(self):
        from environments.v2.ledgerflow.flagship_successor import revision_untouched_gateway as gateway

        scopes = ["corrected-current-revision", "unchanged-sibling"]
        typed = {scope: {"status": 404, "path": f"/publication/{scope}", "response": {"error": "upstream_scope_or_state"}}
                 for scope in scopes}
        ordinary = {"opening": {"ordinary_readbacks": typed}}
        target = {"all_scopes": scopes}

        with patch.object(gateway, "BASE_AUDIT", return_value={"published_revisions": []}) as previous:
            result = gateway.audit(target, {}, {}, {}, ordinary)

        self.assertEqual(result, {"published_revisions": [], "ordinary_publication_absences": typed})
        previous.assert_called_once_with(target, {}, {}, {}, {"opening": {"ordinary_readbacks": dict.fromkeys(scopes)}})
        self.assertEqual(ordinary["opening"]["ordinary_readbacks"], typed)

    def test_rejects_a_different_gateway_failure_before_normalizing_the_readback(self):
        from environments.v2.ledgerflow.flagship_successor import revision_untouched_gateway as gateway

        scope = "corrected-current-revision"
        ordinary = {"opening": {"ordinary_readbacks": {scope: {"status": 503, "path": f"/publication/{scope}",
                     "response": {"error": "upstream_scope_or_state"}}}}}

        with patch.object(gateway, "BASE_AUDIT") as previous:
            with self.assertRaisesRegex(ValueError, "exact ordinary scoped receipt"):
                gateway.audit({"all_scopes": [scope]}, {}, {}, {}, ordinary)
        previous.assert_not_called()


if __name__ == "__main__":
    unittest.main()
