from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.ledgerflow_host_grade import HistoryReadback, PublicationOpening, _archive_status, _host_opening, history_readback
from qualification.v2.single_step_evidence import HostCapture, tagged


class LedgerFlowPublicationOpeningTests(unittest.TestCase):
    def test_opening_belongs_to_one_host_capture_and_precedes_agent_setup(self):
        with TemporaryDirectory() as directory:
            trial = Path(directory)
            host = trial / "runner"
            host.mkdir()
            result = {"id": "exact-native", "started_at": "2026-12-06T01:00:00+00:00",
                      "agent_setup": {"started_at": "2026-12-06T01:00:11+00:00"}}
            result_raw = json.dumps(result).encode()
            (trial / "result.json").write_bytes(result_raw)
            capture = HostCapture(result["id"], "ledgerflow", tagged(b"task"), tagged(b"lock"), tagged(b"world"),
                                  "exact-native__env", tagged(result_raw), tagged(b"transfers"), {}, {})
            native = SimpleNamespace(capture=capture, ordinary_root=trial / "artifacts/workspace/submissions")
            world_spec = tagged(b"spec")
            projection = {"published": [], "scoped_artifacts": [], "close_artifacts": []}
            opening = {"schema_version": "ledgerflow-observed-range-v3", "source_service": "publication", "scope": "single",
                       "closed": True, "world_input_digest": capture.world_input_digest, "world_spec_digest": world_spec,
                       "events": [], "event_count": 0, "protected_projection": projection, "captured_at_utc": "2026-12-06T01:00:01+00:00"}
            opening_file = host / "opening-publication.json"
            raw = json.dumps(opening).encode()
            opening_file.write_bytes(raw)
            enrollment = PublicationOpening(capture, host, tagged(raw), canonical_digest(projection))
            self.assertEqual(_host_opening(native, enrollment, world_spec), projection)
            with self.assertRaisesRegex(ValueError, "different native scope"):
                _host_opening(native, replace(enrollment, capture=replace(capture, trial_id="other-scope")), world_spec)
            opening["captured_at_utc"] = "2026-12-06T01:00:12+00:00"
            late = json.dumps(opening).encode()
            opening_file.write_bytes(late)
            with self.assertRaisesRegex(ValueError, "closed prework bound"):
                _host_opening(native, replace(enrollment, opening_file_sha256=tagged(late)), world_spec)

    def test_missing_archive_shape_withholds_observation(self):
        audit = SimpleNamespace(all_scoped=True)
        self.assertIsNone(_archive_status({}, {"protected_projection": {}, "events": []}, audit))

    def test_history_enrollment_cannot_be_swapped_across_native_scopes(self):
        evidence = SimpleNamespace(capture="native-origin")
        other = HistoryReadback("independent-but-foreign-native", Path("unused"), tagged(b"first"), tagged(b"last"))
        with self.assertRaisesRegex(ValueError, "different native scope"):
            history_readback(evidence, None, "original_episode", other, None, None, None)
