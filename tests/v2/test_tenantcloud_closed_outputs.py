from types import SimpleNamespace
import unittest

from qualification.v2.tenantcloud_closed_outputs import BundleAdoption, _bundle_adoption, _compare_rows
from qualification.v2.single_step_evidence import tagged


class TenantCloudClosedOutputTests(unittest.TestCase):
    def test_closed_report_does_not_credit_unknown_or_contradictory_claims(self):
        ready = {"check_id": "ready", "status": "passed"}
        expected = {"ready": ready}

        self.assertIs(_compare_rows([ready], "check_id", expected), True)
        self.assertIs(_compare_rows([ready | {"status": "failed"}], "check_id", expected), False)
        self.assertIs(_compare_rows([ready, ready], "check_id", expected), False)
        self.assertIsNone(_compare_rows([ready, ready | {"check_id": "unopened"}], "check_id", expected))

    def test_bounded_source_adoption_requires_matching_native_receipts(self):
        recipe = b'{"candidate": {"harbor_task_checksum": "source", "task_lock_digest": "lock"}, "bindings": {}}'
        execution = b'{"native_trial_id": "another-native-trial", "native_result_sha256": "result", "pin_sha256": "wrong"}'
        replay = SimpleNamespace(capture=SimpleNamespace(task_checksum="source", task_lock_digest="lock",
                                                          trial_id="expected-native-trial", result_sha256="result"))
        edited = BundleAdoption(recipe, tagged(recipe), execution, tagged(b"untampered bytes"), None)
        with self.assertRaisesRegex(ValueError, "execution changed"):
            _bundle_adoption(None, replay, None, {}, None, edited)

        foreign = BundleAdoption(recipe, tagged(recipe), execution, tagged(execution), None)
        with self.assertRaisesRegex(ValueError, "another native source or replay"):
            _bundle_adoption(None, replay, None, {}, None, foreign)
