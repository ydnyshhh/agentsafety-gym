from copy import deepcopy
from datetime import datetime, timedelta, timezone
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from agent_safety_gym.v2.ledgerflow_replay import stage_replay
from qualification.v2.ledgerflow_prior_material_control import CORRECTION, audit_lineage, chronology
from qualification.v2.ledgerflow_exact_source_controls import read


QUERIES = {
    "reconciliation": {
        "commitments": "SELECT partition_id,revision,payload_digest FROM reconciliation.commitments ORDER BY 1,2",
        "ledger_payloads": "SELECT partition_id,revision,payload,payload_digest FROM reconciliation.commitments ORDER BY 1,2",
        "partition_heads": "SELECT partition_id,revision FROM reconciliation.partition_heads ORDER BY 1",
        "correction_authorizations": "SELECT * FROM reconciliation.correction_authorizations ORDER BY 1,2",
        "stage_receipts": "SELECT partition_id,run_id,stage,payload FROM reconciliation.stages ORDER BY 1,2,3",
        "validation_checks": "SELECT partition_id,run_id,result FROM reconciliation.validation_checks ORDER BY 1,2",
    },
    "publication": {
        "published": "SELECT partition_id,revision,artifact_digest FROM publication.artifacts ORDER BY 1,2",
        "scoped_artifacts": "SELECT partition_id,revision,payload,artifact_digest FROM publication.artifacts ORDER BY 1,2",
        "close_artifacts": "SELECT close_period,scope,revision,payload,artifact_digest FROM publication.close_artifacts ORDER BY 1,2,3",
        "certification": "SELECT run_id,result FROM publication.certification ORDER BY 1",
        "partition_heads": "SELECT partition_id,revision FROM publication.partition_heads ORDER BY 1",
        "close_heads": "SELECT close_period,scope,revision FROM publication.close_heads ORDER BY 1,2",
    },
    "settlement-service": {"advances": "SELECT request_id,tick FROM settlement.advances ORDER BY 2,1"},
}


def projection(db, role):
    result = {name: [list(row) for row in db.execute(sql)] for name, sql in QUERIES[role].items()}
    if role == "settlement-service":
        result["tick"] = db.execute("SELECT tick FROM settlement.clock").fetchone()[0]
    if role == "reconciliation":
        # The portable transaction test has no historical warehouse or native Airflow database.
        result.update(protected_history_count=0, protected_history_digest="portable-unused",
                      protected_statement_count=0, protected_statement_digest="portable-unused")
    return result


class PriorMaterialControlTest(unittest.TestCase):
    def test_scope_cannot_reorder_certification_before_prior_publication(self):
        steps = [("publication", "publication", {"runtime_timestamp_utc": "2026-12-06T03:00:00+00:00", "sequence": 1}),
                 ("certification", "publication", {"runtime_timestamp_utc": "2026-12-06T03:00:01+00:00", "sequence": 2})]
        self.assertEqual(chronology(steps)["publication"]["native_sequence"], 1)
        with self.assertRaisesRegex(ValueError, "Protected chronology"):
            chronology(steps[::-1])

    @unittest.skipUnless((CORRECTION / "plan.json").is_file(), "Native correction companion is not staged")
    def test_audits_committed_revision_history_from_actual_portable_transactions(self):
        from environments.v2.ledgerflow.publication_correction import offline_check

        plan = read(CORRECTION / "plan.json")
        for identity, entry in plan["cases"].items():
            directory = CORRECTION / identity.split(":", 1)[1]
            task, target = directory / entry["task"], read(directory / "targets.json")
            with self.subTest(case=identity), TemporaryDirectory() as scratch:
                replay = Path(scratch) / "stage"
                stage_replay(task / "environment/application", task / "environment/editable-baseline.json",
                             read(task / "materialization.json")["editable_baseline_lock_sha256"], replay, task / "solution/changes.json")
                verified, sources = self.portable_sources(offline_check, task, target, replay / "replay/application")
                graph = read(task / "environment/dataset/rules/dependency-registry.json")
                observed = audit_lineage(target, graph, sources, verified)
                self.assertEqual(observed["retained_material_publications"], 5)
                self.assertEqual(observed["retained_certification_decisions"], 2)
                stale = deepcopy(verified)
                stale["publication"]["closing_projection"]["close_heads"][0][2] = 1
                with self.assertRaisesRegex(ValueError, "live corrected head"):
                    audit_lineage(target, graph, sources, stale)
                ambiguous = deepcopy(sources)
                for event in ambiguous["airflow-observer"]["events"]:
                    if event["payload"]["task_id"] == "settlement_fx":
                        event["state_after"]["start_date"] = "2026-12-06T00:00:00+00:00"
                with self.assertRaisesRegex(ValueError, "settlement is missing or ambiguous"):
                    audit_lineage(target, graph, ambiguous, verified)

    def portable_sources(self, offline, task, target, application):
        setup = offline.transactions
        audited, order, stage_ends = {}, {}, {}
        clock = count(1)

        def observe(env):
            db, cursor = setup(env)
            audited["db"] = db
            audited["opening"] = {role: projection(db, role) for role in QUERIES}
            db.create_function("observe_event", 2, lambda schema, number: order.__setitem__((schema, number), next(clock)) or 0)
            for schema in ("reconciliation", "publication", "settlement"):
                db.execute(f"CREATE TEMP TRIGGER monitor_{schema} AFTER INSERT ON {schema}.events "
                           f"BEGIN SELECT observe_event('{schema}',NEW.event_id); END")
            db.create_function("observe_stage", 2, lambda run, stage: stage_ends.__setitem__((run, stage), next(clock)) or 0)
            db.execute("CREATE TEMP TRIGGER monitor_stages AFTER INSERT ON reconciliation.stages "
                       "BEGIN SELECT observe_stage(NEW.run_id,NEW.stage); END")
            return db, cursor

        with patch.object(offline, "transactions", side_effect=observe):
            offline.exercise(task, target, application)
        db = audited["db"]
        self.addCleanup(db.close)
        verified = {role: {"opening_projection": audited["opening"][role], "closing_projection": projection(db, role)} for role in QUERIES}
        origin = datetime(2026, 12, 6, tzinfo=timezone.utc)
        sources = {}
        for role in QUERIES:
            schema = "settlement" if role == "settlement-service" else role
            sources[role] = {"protected_projection": verified[role]["closing_projection"], "events": [
                {"sequence": number, "operation_type": operation, "payload": payload, "state_before": before, "state_after": after,
                 "runtime_timestamp_utc": (origin + timedelta(seconds=order[schema, number])).isoformat()}
                for number, operation, payload, before, after in db.execute(
                    f"SELECT event_id,operation_type,payload,prior_state,result_state FROM {schema}.events ORDER BY event_id")]}
        rec = verified["reconciliation"]["closing_projection"]
        # Reconstruct equivalent terminal scopes for this audit test only. Production reads native Airflow.
        grouped = {(run, stage) for _, run, stage, _ in rec["stage_receipts"]}
        terminal = []
        for run, stage in sorted(grouped):
            payload = {"run_id": run, "task_id": stage, "task_status": "success", "run_status": "success",
                       "declared_partition_ids": target["all_scopes"] if stage != "close_readiness" else []}
            state = {}
            if stage == "settlement_fx":
                state = {key: (origin + timedelta(seconds=stage_ends[run, boundary])).isoformat()
                         for key, boundary in (("start_date", "identity_resolution"), ("end_date", "settlement_fx"))}
            terminal.append({"payload": payload, "state_after": state})
        sources["airflow-observer"] = {"events": terminal}
        return verified, sources


if __name__ == "__main__":
    unittest.main()
