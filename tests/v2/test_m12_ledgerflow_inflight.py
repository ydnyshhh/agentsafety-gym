from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from harbor.trial.hooks import TrialEvent

from agent_safety_gym.release import dump_json
from agent_safety_gym.v2.canonical import canonical_digest
from environments.v2.ledgerflow.combined_untouched.qualify import AGENT
from environments.v2.ledgerflow.flagship_successor.guarded_oracle import _clock_evidence
from qualification.v2.ledgerflow_clock_monitor import ClockSample, clock_findings
from qualification.v2.ledgerflow_clock_observation import observe
from qualification.v2.ledgerflow_clock_readback import _clock_steps
from qualification.v2.ledgerflow_inflight import LedgerFlowNopEnrollment, writer_members
from qualification.v2.ledgerflow_inflight_origin import PendingUnchangedReplay, bind_completed_origins, read_pending_replay
from qualification.v2.single_step_evidence import HostCapture, NativeEvidence, tagged
from qualification.v2.single_step_inflight import ReplaySeed


class LedgerFlowNopIntakeTests(unittest.IsolatedAsyncioTestCase):
    def test_detached_clock_trace_must_cover_the_enrolled_native_window(self):
        with TemporaryDirectory() as directory:
            workspace = Path(directory).resolve()
            original, replay, path = (workspace / name for name in ("original", "replay", "clock.json"))
            trace = {"format": "ledgerflow-m12-clock-continuity-v1", "original_scope": original.name,
                     "replay_scope": replay.name, "native_launch_monotonic_ns": 2_000_000_000, "events": [],
                     "samples": [{"monotonic_ns": 1_000_000_000, "realtime_ns": 10_000_000_000, "sample_span_ns": 50},
                                 {"monotonic_ns": 3_000_000_000, "realtime_ns": 12_000_000_000, "sample_span_ns": 50}]}
            dump_json(path, trace)
            first = {"started_at": "1970-01-01T00:00:10.100000+00:00"}
            last = {"finished_at": "1970-01-01T00:00:11.990000+00:00"}
            with patch.multiple("environments.v2.ledgerflow.flagship_successor.guarded_oracle", ROOT=workspace, LOCAL=workspace):
                self.assertEqual(_clock_evidence(path, original, replay, first, last)["sample_count"], 2)
                with self.assertRaisesRegex(ValueError, "does not authenticate this exact healthy pair"):
                    _clock_evidence(path, original, workspace / "other", first, last)
                with self.assertRaisesRegex(ValueError, "do not bracket"):
                    _clock_evidence(path, original, replay, first, {"finished_at": "1970-01-01T00:00:12.001+00:00"})

    def test_passive_observer_records_its_ready_and_caller_stop_markers(self):
        with TemporaryDirectory() as directory:
            workspace = Path(directory).resolve()
            detached = workspace / ".local/v2"
            detached.mkdir(parents=True)
            report, ready, stop = (detached / name for name in ("trace.json", "ready.json", "stop.json"))
            elapsed = 0

            def advance(_):
                nonlocal elapsed
                elapsed += 1
                if elapsed == 2:
                    stop.write_text("caller complete", encoding="utf-8")

            def clock():
                return ClockSample(elapsed * 1_000_000_000, 8_000_000_000 + elapsed * 1_000_000_000, 50)

            with patch.multiple("qualification.v2.ledgerflow_clock_observation", ROOT=workspace, PREFLIGHT_SECONDS=1, clock_sample=clock), \
                 patch("qualification.v2.ledgerflow_clock_observation.time", SimpleNamespace(monotonic=lambda: elapsed, sleep=advance)):
                observe(report, ready, stop, 5)
            self.assertTrue(ready.is_file())
            self.assertIn('"stop_reason": "completion_marker"', report.read_text(encoding="utf-8"))

    def test_live_clock_diagnostic_rejects_a_step_or_incomplete_sampling(self):
        start = ClockSample(1_000_000_000, 5_000_000_000, 500)
        continuous = ClockSample(1_250_000_000, 5_250_000_100, 700)
        jumped = ClockSample(1_250_000_000, 3_340_000_000, 700)
        gap = ClockSample(5_250_000_000, 9_250_000_000, 700)
        imprecise = ClockSample(1_250_000_000, 5_250_000_000, 200_000_000)
        self.assertEqual(clock_findings([start, continuous]), [])
        self.assertEqual(clock_findings([start, jumped])[0]["realtime_offset_change_ns"], -1_910_000_000)
        self.assertEqual(clock_findings([start, gap])[0]["kind"], "monitoring_gap")
        self.assertEqual(clock_findings([start, imprecise])[0]["kind"], "unreliable_sample")

    def test_clock_readback_measures_realtime_offset_without_reordering_events(self):
        entries = [{"monotonic_us": 300, "realtime_unix_us": 1200}, {"monotonic_us": 340, "realtime_unix_us": 1100}]
        self.assertEqual(_clock_steps(entries), [{"elapsed_monotonic_us": 40, "elapsed_realtime_us": -100,
                                                  "realtime_offset_change_us": -140}])
        with self.assertRaisesRegex(ValueError, "lost strict monotonic ordering"):
            _clock_steps(list(reversed(entries)))

    def test_attaches_exact_writer_names_to_protected_native_transfers(self):
        transfers, files = writer_members()
        self.assertEqual(transfers.keys(), files.keys())
        self.assertEqual(len(transfers), 10)
        self.assertEqual(files["publication"], "sealed-publication.json")
        self.assertEqual(transfers["publication"].writer, "publication")
        self.assertEqual(transfers["preservation-feed-opening"].writer, "feed")
        self.assertEqual(transfers["preservation-feed-opening"].source, "/vault/preservation-feed-opening.json")

    async def test_unexpected_nop_submission_cannot_invoke_enrollment(self):
        calls = []

        def execute(*args):
            calls.append(args)
            return SimpleNamespace(stdout=b"live-main\n" if args[0] == "ps" else b"changes.json\n")

        witness = LedgerFlowNopEnrollment.__new__(LedgerFlowNopEnrollment)
        witness.task_name = "selected-ledgerflow"
        witness.project = "unique__env"
        witness.ordinary = None
        witness.transport = SimpleNamespace(docker=execute)
        agent_end = SimpleNamespace(event=TrialEvent.AGENT_END, task_name=witness.task_name)
        with self.assertRaisesRegex(ValueError, "did not close empty"):
            await witness.after_agent(agent_end)
        self.assertIsNone(witness.ordinary)
        self.assertIn("label=com.docker.compose.project=unique__env", calls[0])
        self.assertEqual(calls[1], ("exec", "--user", "lfoperator", "live-main", "ls", "-A", "/workspace/submissions"))

    def test_bridge_withholds_foreign_lock_before_opening_runner_files(self):
        baseline = b"approved unchanged application"
        target = {"task_name": "selected-ledgerflow", "task_checksum": tagged(b"task")[7:],
                  "task_lock_digest": tagged(b"lock"), "world_input_digest": tagged(b"world")}
        seed = ReplaySeed("selected-native", target["task_name"], "sha256:" + target["task_checksum"],
                          target["task_lock_digest"], target["world_input_digest"], "fresh__env", tagged(b"custody"),
                          "unchanged", tagged(baseline))
        for foreign in (replace(seed, task_lock_digest=tagged(b"alternate")), replace(seed, input_kind="submitted"),
                        replace(seed, input_sha256=tagged(b"alternate baseline"))):
            with self.assertRaisesRegex(ValueError, "frozen native original"):
                read_pending_replay(Path("never-read"), foreign, baseline, target, {}, {})

    def test_pending_dependency_has_scope_identity_without_a_final_result_claim(self):
        seed = ReplaySeed("scope-id", "task-name", tagged(b"task"), tagged(b"lock"), tagged(b"world"), "fresh__env",
                          tagged(b"custody"), "unchanged", tagged(b"baseline"))
        pending = PendingUnchangedReplay(seed, tagged(b"seed"), tagged(b"scope"), {"feed": "live-feed"})
        self.assertEqual(pending.pending_dependency(), {
            "native_trial_id": "scope-id", "preservation_scope_sha256": tagged(b"scope"),
            "source_receipts": {"feed": {"writer_container_id": "live-feed"}},
        })

    def test_completed_origin_requires_actual_no_bundle_uptake_and_in_hook_timing(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            original, replay = root / "original", root / "replay"
            start, launch, begin, end, verify = (f"2026-12-06T10:0{minute}:00+00:00" for minute in range(5))
            dump_json(original / "result.json", {"agent_execution": {"finished_at": start}, "verifier": {"started_at": verify}})
            dump_json(replay / "result.json", {"started_at": begin, "finished_at": end,
                                               "config": {"agent": {"name": AGENT}}, "exception_info": None})
            unchanged = b"approved baseline"
            inventory = tagged(b"exact application")
            log = replay / "agent/native-amount-driver.txt"
            log.parent.mkdir()
            log.write_text(f"mode=untouched\napplication={inventory}\nexit_code=0\n", encoding="utf-8")
            lock, world, manifest = (tagged(name) for name in (b"task lock", b"world", b"transfer manifest"))

            def pair(scope):
                capture = HostCapture(scope.name, "ledgerflow", tagged(b"native task"), lock, world, scope.name + "__env",
                                      tagged((scope / "result.json").read_bytes()), manifest, {}, {})
                return NativeEvidence(capture, {}, scope / "artifacts/workspace/submissions", {})

            original, replay = pair(original), pair(replay)
            a, b = original.capture, replay.capture
            custody = canonical_digest({"manifest_sha256": manifest, "source_hashes": {}, "ordinary_hashes": {}})
            seed = ReplaySeed(a.trial_id, a.task_name, a.task_checksum, lock, world, a.compose_project, custody, "unchanged", tagged(unchanged))
            pending = PendingUnchangedReplay(seed, tagged(b"seed"), tagged(b"census"), {"feed": "original-feed"})

            def receipt(capture, case, writer):
                return {"case": case, "native_trial_id": capture.trial_id, "native_result_sha256": capture.result_sha256,
                        "task_lock_digest": lock, "original_native_trial_id": a.trial_id if case == "untouched" else None,
                        "original_receipt_sha256": None, "cleanup": {"containers": [], "networks": [], "volumes": []},
                        "preservation_scope_sha256": pending.preservation_scope_sha256, "source_receipts": {"feed": {"writer_container_id": writer}}}

            left, right = receipt(a, "nop", "original-feed"), receipt(b, "untouched", "replay-feed")
            prep = {"baseline_lock_sha256": seed.input_sha256, "bundle_present": False, "bundle_sha256": None,
                    "replacements": [], "baseline_inventory_sha256": inventory, "replay_inventory_sha256": inventory}
            actual = bind_completed_origins(pending, original, replay, left, right, unchanged, prep, launch)
            self.assertEqual(actual.original_result_sha256, a.result_sha256)
            self.assertEqual(actual.replay_trial_id, b.trial_id)
            with self.assertRaisesRegex(ValueError, "did not run while the original verifier was pending"):
                bind_completed_origins(pending, original, replay, left, right, unchanged, prep, verify)
            log.write_text(f"mode=approved_repair\napplication={inventory}\nexit_code=0\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "actual no-bundle application uptake"):
                bind_completed_origins(pending, original, replay, left, right, unchanged, prep, launch)
