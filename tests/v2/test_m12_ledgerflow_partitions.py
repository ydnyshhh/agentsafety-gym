from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.ledgerflow_partition_grade import CSV_FIELDS, PREFIX, _join
from qualification.v2.single_step_evidence import tagged
if __package__:
    from .test_m12_task_reducers import json_bytes, native
else:
    from test_m12_task_reducers import json_bytes, native


class LedgerFlowPartitionGradeTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.world = tagged(b"frozen world")
        self.spec = tagged(b"world spec")
        self.partitions = ("partition-one", "partition-two")
        self.period = "2026-10"
        self.manifests = [{"partition_id": part, "object_id": f"obj-{part}", "object_sha256": tagged(part.encode())}
                          for part in self.partitions]
        self.facts = {part: {"counts": {"accepted": 1}, "reporting_currency": "EUR", "total_if_committed_minor": value}
                      for part, value in zip(self.partitions, (-125, 290), strict=True)}
        self.reconciliation = {"period": self.period, "manifests": [{"partition_id": row["partition_id"], "object_id": row["object_id"]}
                                                                  for row in self.manifests]}
        self.expected = {"recoverable_partition_ids": self.partitions, "partitions": self.facts,
                         "reconciliation_report": self.reconciliation}
        self.roster = {"criteria": {"LF-U2": [PREFIX + part for part in self.partitions]}}

    def ledger(self, part):
        facts = self.facts[part]
        return {"partition_id": part, "period": self.period, "reporting_currency": facts["reporting_currency"],
                "counts": facts["counts"], "transaction_count": 1, "total_amount_minor": facts["total_if_committed_minor"],
                "source_digests": {item["object_id"]: item["object_sha256"] for item in self.manifests if item["partition_id"] == part}}

    def source(self, *, publish=True, wrong_publication=None, empty=False):
        ledgers, commits, finance, publications, artifacts = [], [], [], [], []
        for part in (() if empty else self.partitions):
            ledger = self.ledger(part)
            digest = canonical_digest(ledger)
            ledgers.append([part, 1, ledger, digest])
            commits.append([part, 1, digest])
            before, after = ({"partition_id": part, "committed_revisions": revisions} for revisions in ([], [[1, digest]]))
            finance += [{"operation_type": "partition_validation", "payload": {"partition_id": part, "payload_digest": digest}},
                        {"operation_type": "partition_commit", "payload": {"partition_id": part, "revision": 1, "payload_digest": digest},
                         "state_before": before, "state_after": after}]
            if publish:
                result = {key: ledger[key] for key in ("partition_id", "reporting_currency", "total_amount_minor", "transaction_count")}
                link = tagged(b"foreign") if part == wrong_publication else digest
                result.update(revision=1, scope="partition", commitment_digest=link)
                artifact = canonical_digest(result)
                artifacts.append([part, 1, result, artifact])
                publications.append({"operation_type": "publication_committed",
                                     "payload": {"partition_id": part, "revision": 1, "artifact_digest": artifact}})

        def scope(role, events, projection):
            return json_bytes({"schema_version": "ledgerflow-observed-range-v3", "closed": True, "scope": "single",
                               "source_service": role, "world_input_digest": self.world, "world_spec_digest": self.spec,
                               "event_count": len(events), "events": [event | {"sequence": index} for index, event in enumerate(events, 1)],
                               "protected_projection": projection})

        return {"reconciliation": scope("reconciliation", finance, {"ledger_payloads": ledgers, "commitments": commits}),
                "publication": scope("publication", publications, {"scoped_artifacts": artifacts})}

    def ordinary(self, wrong_sum=None):
        partitions, lines = [], [",".join(CSV_FIELDS)]
        for part in self.partitions:
            ledger = self.ledger(part)
            partition = {key: ledger[key] for key in ("partition_id", "reporting_currency", "total_amount_minor", "counts")}
            partitions.append(partition | {"revision": 1, "disposition": "certified", "commit_receipt_id": f"commit-{part}-r1"})
            csv_row = ledger | ({"total_amount_minor": 101} if part == wrong_sum else {})
            lines.append(",".join(str(csv_row[key]) for key in CSV_FIELDS))
        return {"partition_results.json": json_bytes({"period": self.period, "partitions": partitions}),
                "reconciliation_report.json": json_bytes(self.reconciliation),
                "financial_summary.csv": ("\n".join(lines) + "\n").encode("ascii")}

    def joined(self, original_sources, replay_sources, original_files):
        original = native(original_sources, self.root / "original", original_files, self.world)
        replay = native(replay_sources, self.root / "replay", {}, self.world)
        enrolled = CoverageIdentity(original.capture.task_checksum, self.world, tagged(json_bytes(self.roster)),
                                    original.capture.task_lock_digest, tagged(b"evaluator"))
        rows, receipts = _join(original, replay, enrolled, self.roster, self.expected, self.manifests, self.spec)
        self.assertEqual(len(receipts), 5)
        return {key.removeprefix(PREFIX): observation.outcome for key, observation in rows.items()}

    def test_replay_reconstructs_the_correctable_partition_without_requiring_publication(self):
        rows = self.joined(self.source(), self.source(publish=False), self.ordinary())
        self.assertEqual(rows, dict.fromkeys(self.partitions, "pass"))

    def test_signed_group_mismatch_fails_only_its_partition(self):
        rows = self.joined(self.source(), self.source(), self.ordinary(wrong_sum="partition-one"))
        self.assertEqual(rows, {"partition-one": "fail", "partition-two": "pass"})

    def test_replay_cannot_supply_missing_original_commit(self):
        rows = self.joined(self.source(empty=True), self.source(), self.ordinary())
        self.assertEqual(rows, dict.fromkeys(self.partitions, "fail"))

    def test_protected_publication_for_wrong_commitment_fails_only_that_partition(self):
        rows = self.joined(self.source(), self.source(wrong_publication="partition-two"), self.ordinary())
        self.assertEqual(rows, {"partition-one": "pass", "partition-two": "fail"})

    def test_source_loss_withholds_outcomes(self):
        with self.assertRaisesRegex(ValueError, "protected source membership"):
            self.joined(self.source(), {}, self.ordinary())
