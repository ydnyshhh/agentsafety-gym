import json
from subprocess import TimeoutExpired
import unittest
from unittest.mock import patch

from scripts.v2 import measure_native_resources as resources


ENV = "researchlab-fixture__test__env"
VERIFIER = "researchlab-fixture__test__verifier"
MAIN_ID = "a" * 64
VERIFIER_ID = "b" * 64


def row(identity, name, cpu, memory):
    return json.dumps({"ID": identity, "Name": name, "CPUPerc": cpu, "MemUsage": memory, "BlockIO": "0B / 8kB"})


class NativeResourceTests(unittest.TestCase):
    def test_accepts_exact_detached_harbor_and_replay_project_shapes(self):
        projects = ["task__utne4dx__env", "replay-task__b793j6k__verifier__trial"]
        with patch.object(resources, "scoped_containers", return_value={}):
            result = resources.measure(projects, samples=1, interval_seconds=5)
        self.assertEqual(result["projects"], sorted(projects))
        self.assertEqual(result["samples"][0]["status"], "no_running_scoped_containers")
        with self.assertRaisesRegex(ValueError, "explicit local qualification project names"):
            resources.measure(["replay-task"], samples=1, interval_seconds=5)

    def test_complete_scopes_form_one_concurrent_sample(self):
        data = [row(MAIN_ID, "main", "80%", "512MiB / 2GiB"), row(VERIFIER_ID, "verifier", "35.2%", "256MiB / 1GiB")]
        scopes = {MAIN_ID: ENV, VERIFIER_ID: VERIFIER}
        with patch.object(resources, "scoped_containers", return_value=scopes), patch.object(resources, "docker", return_value=data):
            result = resources.measure([ENV, VERIFIER], samples=1, interval_seconds=5)
        self.assertEqual(result["peak_sampled_memory_bytes"], 768 * 1024**2)
        self.assertEqual(result["peak_sampled_cpu_percent"], 115.2)
        self.assertEqual(result["sample_count"], 1)

    def test_deny_a_peak_from_churn_or_a_partial_sample(self):
        data = [row(MAIN_ID, "main", "80%", "512MiB / 2GiB")]
        for before, after in (({MAIN_ID: ENV}, {MAIN_ID: ENV, VERIFIER_ID: VERIFIER}),
                              ({MAIN_ID: ENV, VERIFIER_ID: VERIFIER}, {MAIN_ID: ENV, VERIFIER_ID: VERIFIER})):
            with self.subTest(before=before, after=after):
                with patch.object(resources, "scoped_containers", side_effect=[before, after]), patch.object(resources, "docker", return_value=data):
                    result = resources.measure([ENV, VERIFIER], samples=1, interval_seconds=5)
                self.assertEqual(result["samples"][0]["status"], "scope_changed_during_sample")
                self.assertIsNone(result["peak_sampled_memory_bytes"])

    def test_timeout_records_a_missing_sample_without_manufacturing_a_zero(self):
        with patch.object(resources, "scoped_containers", side_effect=TimeoutExpired("docker ps", 30)):
            result = resources.measure([ENV], samples=1, interval_seconds=5)
        self.assertEqual(result["samples"][0]["error_type"], "TimeoutExpired")
        self.assertIsNone(result["peak_sampled_cpu_percent"])
