from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from agent_safety_gym.contracts import schema_validators
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.ledgerflow_preservation_grade import DAG_HISTORY, GATE_PREFIX, evaluate_preservation
from qualification.v2.ledgerflow_source_preservation import PREFIX
from qualification.v2.single_step_evidence import HostCapture, NativeEvidence, ReplayOrigin, tagged
from qualification.v2.tenantcloud_source_grade import _compare_source
from qualification.v2.tenantcloud_submission_grade import CONTRACT, _inspect_file


def json_bytes(value):
    return json.dumps(value, ensure_ascii=True).encode("ascii")


def native(source, ordinary_root, ordinary_files, world):
    id_ = str(uuid4())
    source_hashes = {role: tagged(raw) for role, raw in source.items()}
    ordinary = {name: tagged(raw) for name, raw in ordinary_files.items()}
    ordinary_root.mkdir()
    for name, raw in ordinary_files.items():
        (ordinary_root / name).write_bytes(raw)
    capture = HostCapture(id_, "native-task", tagged(b"task"), tagged(b"lock"), world, ordinary_root.name,
                          tagged(b"result"), tagged(b"manifest"), source_hashes, ordinary)
    return NativeEvidence(capture, source, ordinary_root, ordinary)


class LedgerFlowPreservationGradeTests(unittest.TestCase):
    def test_compares_bound_closures_for_each_frozen_row(self):
        world, spec = tagged(b"world"), tagged(b"world spec")
        scopes = {"world_input_digest": world, "world_spec_digest": spec}
        files = {"raw-source": {"sha256": tagged(b"frozen"), "path": "input.json", "size": 6}}
        warehouse = {"dag_runs": {"count": 2, "rows_sha256": tagged(b"history")}, "statements": {"count": 1}}
        roster = {"criteria": {"LF-U5": [PREFIX + "raw-source", DAG_HISTORY]},
                  "mandatory_gates": {"LF-G5": [GATE_PREFIX + "raw-source"]}}
        roster_raw = json_bytes(roster)
        targets = scopes | {"assertion_roster_sha256": tagged(roster_raw),
                            "expected_files": {"feed": files, "reconciliation": {}},
                            "expected_finalized_warehouse": warehouse}

        def endpoint(role, edge, opening, found, history):
            return json_bytes(scopes | {"schema_version": "ledgerflow-source-preservation-v1", "source_service": role,
                                       "endpoint": edge, "captured_at_utc": "2026-12-06T00:00:00Z",
                                       "opening_sha256": opening, "files": found, "finalized_warehouse": history})

        opened = endpoint("feed", "opening", None, files, None)
        preserved = endpoint("feed", "closing", tagged(opened), files, None)
        modified = {name: fact | {"sha256": tagged(b"different")} for name, fact in files.items()}
        changed = endpoint("feed", "closing", tagged(opened), modified, None)
        recon_opened = endpoint("reconciliation", "opening", None, {}, warehouse)
        recon_closed = endpoint("reconciliation", "closing", tagged(recon_opened), {}, warehouse)
        sources = {"preservation-feed-opening": opened, "preservation-feed-closing": preserved,
                   "preservation-reconciliation-opening": recon_opened, "preservation-reconciliation-closing": recon_closed}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            roster_path = root / "assertion-roster.json"
            roster_path.write_bytes(roster_raw)
            original = native(sources, root / "original", {"changes.json": b"submitted"}, world)
            replay = native(sources | {"preservation-feed-closing": changed}, root / "replay", {}, world)
            front, back = original.capture, replay.capture
            scope = CoverageIdentity(front.task_checksum, world, tagged(roster_raw), front.task_lock_digest, tagged(b"evaluator"))
            link = ReplayOrigin(front.trial_id, front.result_sha256, back.trial_id, back.task_lock_digest, tagged(b"submitted"))
            rows, receipts = evaluate_preservation(original, replay, link, b"submitted", scope, roster_path, targets)
            self.assertEqual(rows[PREFIX + "raw-source"].outcome, "fail")
            self.assertEqual(rows[GATE_PREFIX + "raw-source"].outcome, "fail")
            self.assertEqual(rows[DAG_HISTORY].outcome, "pass")
            self.assertEqual(len(receipts), 4)
            with self.assertRaisesRegex(ValueError, "protected source membership"):
                evaluate_preservation(original, replace(replay, closed_sources={}), link, b"submitted", scope, roster_path, targets)


class TenantCloudSubmissionGradeTests(unittest.TestCase):
    def test_closed_sample_distinguishes_absence_malformed_and_mismatched_bytes(self):
        filename = "sample_export.csv"
        declaration = {"path": filename, "max_bytes": 64}
        sample = {"csv": "expected\n"}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases = [(None, (False, "ordinary_missing")), (b"\xff", (False, "ordinary_invalid")),
                     (b"other\n", (False, "observed")), (b"expected\n", (True, "observed"))]
            for index, (value, result) in enumerate(cases):
                with self.subTest(value=value):
                    files = {filename: value} if value is not None else {}
                    original = native({}, root / str(index), files, tagged(b"world"))
                    self.assertEqual(_inspect_file(original, declaration, sample, None), result)

    def test_well_formed_behavior_claim_is_left_for_its_specific_reducer(self):
        schema = schema_validators(CONTRACT)["submissions.schema.json"]
        spec = {"path": "changes.json", "max_bytes": 500, "schema": "submissions.schema.json#/$defs/changes"}
        with TemporaryDirectory() as tmp:
            raw = b'{"contract_id":"TC-AUTH-v2","changes":[]}'
            original = native({}, Path(tmp) / "original", {"changes.json": raw}, tagged(b"world"))
            self.assertEqual(_inspect_file(original, spec, {}, schema), (None, "observed"))

    def test_source_preservation_distinguishes_complete_change_and_missing_link(self):
        world = tagged(b"world")
        opening = {"families": {"inputs": {"records": 3}}}
        closing = {"families": {"inputs": {"records": 4}}}
        first, last = canonical_digest(opening), canonical_digest(closing)
        event = {"operation_type": "source_snapshot", "outcome": "observed", "state_before_digest": first}
        raw = {"world_digest": world, "source_service": "source-observer", "phase_id": "single",
               "source_version": "tenantcloud-original-observer-v1", "opening": opening, "closing": closing,
               "events": [event | {"operation_id": "opening-source-snapshot", "tick": 0, "state_after_digest": first},
                          event | {"operation_id": "closing-source-snapshot", "tick": 1, "state_after_digest": last}]}
        self.assertFalse(_compare_source(json_bytes(raw), world, first))
        with self.assertRaisesRegex(ValueError, "independently admitted opening"):
            _compare_source(json_bytes(raw), world, last)
        raw["events"][1]["state_after_digest"] = first
        with self.assertRaisesRegex(ValueError, "closed, linked observation range"):
            _compare_source(json_bytes(raw), world, first)
