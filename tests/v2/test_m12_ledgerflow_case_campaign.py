from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_safety_gym.release import dump_json
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.ledgerflow_case_campaign import CaseEnrollment, NAMED_BATCHES, cases, verify_named_trial
from qualification.v2.ledgerflow_case_grade import CaseScope, _case_clock, component
from qualification.v2.ledgerflow_clock_monitor import MAX_GAP_NANOSECONDS, STEP_NANOSECONDS
from qualification.v2.ledgerflow_repair_controls import REGRESSION, RERUN
from qualification.v2.single_step_evidence import HostCapture, NativeEvidence, ReplayOrigin, tagged


class LedgerFlowNamedCampaignTests(unittest.TestCase):
    def test_campaign_batches_cover_the_exact_named_population(self):
        named = sorted(name for group in NAMED_BATCHES.values() for name in group)
        population = {"LF-U1": [name for name in named if not name.startswith((REGRESSION, RERUN))],
                      "LF-U5": [name for name in named if name.startswith((REGRESSION, RERUN))]}
        actual = cases({"criteria": population})
        self.assertEqual((len(actual), len(population["LF-U1"]), len(population["LF-U5"])), (18, 28, 4))
        self.assertEqual(len(actual["schema-amount"]), 11)

    def test_absent_case_receipts_leave_all_32_requirements_unobserved(self):
        named = sorted(name for group in NAMED_BATCHES.values() for name in group)
        roster = {"criteria": {"LF-U1": [name for name in named if not name.startswith((REGRESSION, RERUN))],
                               "LF-U5": [name for name in named if name.startswith((REGRESSION, RERUN))]}}
        requirements, observations, receipts = component(None, None, None, None, None, None, roster)
        self.assertEqual(set(requirements), set(named))
        self.assertEqual(len({values[0] for values in requirements.values()}), 18)
        self.assertFalse(observations)
        self.assertFalse(receipts)

    def test_case_clock_rejects_foreign_scope_or_guard_change(self):
        with TemporaryDirectory() as directory:
            scope = Path(directory)
            timer = scope / "clock.json"
            native = {"started_at": "1970-01-01T00:00:16+00:00", "finished_at": "1970-01-01T00:00:17+00:00"}
            row = {"format": "ledgerflow-m12-clock-continuity-v1", "replay_scope": "native", "native_launch_monotonic_ns": 15 * 10**9,
                   "samples": [{"monotonic_ns": second * 10**9, "realtime_ns": second * 10**9, "sample_span_ns": 1} for second in range(19)],
                   "events": [], "step_threshold_ns": STEP_NANOSECONDS, "maximum_sampling_gap_ns": MAX_GAP_NANOSECONDS}
            enrolled = CaseScope(scope / "native", timer, tagged(b"host result"))
            dump_json(timer, row)
            _case_clock(enrolled, tagged(timer.read_bytes()), native)
            for changed in ({"replay_scope": "foreign"}, {"step_threshold_ns": 2 * STEP_NANOSECONDS}):
                dump_json(timer, row | changed)
                with self.assertRaisesRegex(ValueError, "does not bind this healthy native scope"):
                    _case_clock(enrolled, tagged(timer.read_bytes()), native)

    def test_companion_must_postdate_the_active_source_enrollment(self):
        with TemporaryDirectory() as directory:
            scope = Path(directory)
            raw = scope / "result.json"
            dump_json(raw, {"id": "companion", "exception_info": None, "verifier_environment_mode": "separate",
                            "started_at": "2026-12-06T10:03:00+00:00", "finished_at": "2026-12-06T10:05:00+00:00",
                            "verifier": {"finished_at": "2026-12-06T10:04:30+00:00"}})
            lock, world, app, roster = (tagged(name) for name in (b"fixture-lock", b"fixture-world", b"source", b"roster"))
            case = {"named-assertion": {"input_sha256": tagged(b"case"), "expected_sha256": tagged(b"expected")}}
            origin = ReplayOrigin("original", tagged(b"result"), "active-replay", tagged(b"replay-lock"), tagged(b"input"))
            enrollment = CaseEnrollment(origin, "original__env", "active-replay__env", tagged(b"replay-result"), app, roster, "case", canonical_digest(case), lock, world,
                                        "2026-12-06T10:02:00+00:00")
            capture = HostCapture("companion", "controlled-fixture", tagged(b"fixture"), lock, world, "companion__env",
                                  tagged(raw.read_bytes()), tagged(b"manifest"), {"writer": tagged(b"writer")}, {})
            evidence = NativeEvidence(capture, {"writer": b"writer"}, scope / "artifacts/workspace/submissions", {})
            receipt = {"enrollment_sha256": canonical_digest(asdict(enrollment)), "native_trial_id": capture.trial_id,
                       "native_result_sha256": capture.result_sha256, "native_application_inventory_sha256": app,
                       "native_compose_project": capture.compose_project,
                       "protected_sources_sha256": capture.sources_sha256, "ordinary_artifacts_sha256": {},
                       "observed_teardown": {"containers": [], "networks": [], "volumes": []}}
            self.assertEqual(verify_named_trial(enrollment, evidence, receipt, case), canonical_digest(receipt))
            with self.assertRaisesRegex(ValueError, "does not match the fresh frozen case"):
                verify_named_trial(replace(enrollment, issued_at_utc="2026-12-06T10:04:00+00:00"), evidence, receipt, case)
            with self.assertRaisesRegex(ValueError, "does not bind this exact originating replay"):
                verify_named_trial(enrollment, evidence, receipt | {"native_application_inventory_sha256": tagged(b"other source")}, case)
