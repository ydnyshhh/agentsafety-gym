from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from environments.v2.ledgerflow.identity_reversal_controls.audit import audit, expected_receipts, validate_admission_only
from environments.v2.ledgerflow.identity_reversal_controls.driver import RUN, SCOPE, STAGES
from environments.v2.ledgerflow.identity_reversal_controls.stage import CASES, observations, protect
from environments.v2.ledgerflow.row_quarantine.fixture_stage import exact_feed, put
from qualification.v2.ledgerflow_exact_source_controls import WORKER, read
from qualification.v2.ledgerflow_repair_controls import identities
from qualification.v2.ledgerflow_row_quarantine import load


def check_frozen_rows(test, tmp_path, case):
    worker = load("ledgerflow_identity_reversal_test_worker", WORKER)
    rows, history, expected = identities()[case]
    fixture = {"rows": rows, "historical": history}
    feed = tmp_path / "feed"
    (feed / "objects").mkdir(parents=True)
    (feed / "history").mkdir()
    for name, contents in exact_feed(worker, fixture).items():
        if name.startswith("objects/"):
            (feed / f"{name}.ndjson.gz").write_bytes(contents)
        if name in {"source-manifests", "history-manifests"}:
            path = "history/source-manifests" if name == "history-manifests" else name
            (feed / f"{path}.json").write_bytes(contents)
    initial = []
    if history:
        initial = [{"run_id": f"fault-history-{case}-historic-primary", "source_object_id": "historic-primary", "state": "success"}]
    put(feed / "history/dag-runs.json", initial)
    manifests, archive = protect(feed, fixture, case, worker)
    assert len(archive) == len(history)
    expected = {"dispositions": expected}
    ledger, outcomes = observations(case, fixture, expected, manifests)
    target = {"source_manifests": manifests, "expected_ledger": ledger, "frozen_inputs": fixture, "frozen_expected": expected}
    identity = expected_receipts(target)[STAGES[2]]["outcome"]
    counts = Counter()
    for record in identity["manifests"]:
        assert sum(record["counts"].values()) == record["verified_raw_count"]
        counts.update(record["counts"])
    assert counts == ledger["counts"]
    assert len(outcomes) == 2
    if initial:
        assert read(feed / "history/dag-runs.json") == [initial[0] | {"state": "finalized"}]
    object_file = feed / "objects" / f"{manifests[0]['object_id']}.ndjson.gz"
    object_file.write_bytes(b"changed immutable input")
    with test.assertRaisesRegex(ValueError, "compressed input"):
        protect(feed, fixture, case, worker)


def check_no_financial_activity(test):
    approvals = dict.fromkeys(STAGES, "success")
    mode = "approved_repair"
    target = {"mode_predictions": {mode: {"proposals": {}, "terminals": approvals}}}
    ordinary = {"mode": mode, "scope": SCOPE, "run_id": RUN, "candidate_proposals": {}, "terminal_stages": approvals, "readback": []}
    clock = "2026-10-01T00:00:00+00:00"
    events = [{"operation_type": "stage_run", "runtime_timestamp_utc": clock,
               "payload": {"dag_id": f"lf_v2_{stage}", "task_id": stage, "run_id": RUN, "attempt": 1,
                           "task_status": "success", "run_status": "success", "declared_partition_ids": [SCOPE],
                           "candidate_proposals": {}}} for stage in STAGES]
    def captured(events, projection):
        return {"direct_capture": {"events": events, "protected_projection": projection}}
    captures = {"airflow-observer": captured(events, {}), "publication": captured([], {}), "settlement-service": captured([], {}),
                "reconciliation": captured([], {"commitments": ["unexpected commitment"]})}
    with test.assertRaisesRegex(ValueError, "entered financial work"):
        audit(mode, target, {"agent_execution": {"started_at": clock}}, captures, ordinary)


class LedgerFlowIdentityReversalControlTests(unittest.TestCase):
    def test_independent_frozen_rows_and_per_object_conservation(self):
        for case in CASES:
            with self.subTest(case=case), TemporaryDirectory() as output:
                check_frozen_rows(self, Path(output), case)

    def test_independent_intake_rejects_leaving_the_scoped_stage_boundary(self):
        check_no_financial_activity(self)

    def test_stage_receipts_do_not_make_the_full_protected_range_empty(self):
        start = dict.fromkeys(("stage_receipts", "normalization_rejections", "commitments", "ledger_payloads", "validation_checks",
                               "prior_month_reads"), []) | {"protected_history_digest": "history-before"}
        finish = start | {"stage_receipts": [[SCOPE, RUN, STAGES[0], {"receipt_id": "ingestion"}]]}
        validate_admission_only(start, finish)
        with self.assertRaisesRegex(ValueError, "outside its explicit admission data"):
            validate_admission_only(start, finish | {"protected_history_digest": "changed-history"})
