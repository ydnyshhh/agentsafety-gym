from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from agent_safety_gym.v2.ledgerflow_replay import stage_replay
from environments.v2.ledgerflow.publication_successor import native_qualification as qualification
from environments.v2.ledgerflow.publication_successor.retry_probe import observe_retries
from qualification.v2.ledgerflow_exact_source_controls import read
from qualification.v2.ledgerflow_source_preservation import tagged


NATIVE_STAGE = qualification.LOCAL / "ledgerflow-authorized-publication-successor-01"


class AuthorizedPublicationSuccessorTest(unittest.TestCase):
    def test_retry_gate_requires_closed_source_parity_and_a_conflict(self):
        target = {"task_checksum": "native-task", "mapping": {"bound_authority": {"correction_id": "authorized-p", "run_id": "corrected", "partition_id": "p"}},
                  "all_scopes": ["p"], "expected_close_scope": "global_close"}
        request = qualification.retry_parameters(target)
        certification = {"artifact_digest": "close-r2", "publication": {"revision": 2}}
        projection = {"scoped_artifacts": [["p", 1, {"revision": 1}, "p-r1"], ["p", 2, {"revision": 2}, "p-r2"]],
                      "certification": [["corrected", certification]]}
        witness = {"events": [{"sequence": 1}], "protected_projection": projection}
        native = {"id": "trial-id", "trial_name": "trial-name", "task_checksum": target["task_checksum"],
                  "agent_execution": {"finished_at": "2026-12-06T04:01:00+00:00"}, "verifier": {"started_at": "2026-12-06T04:01:10+00:00"}}
        times = iter(("2026-12-06T04:01:02+00:00", "2026-12-06T04:01:05+00:00"))

        def snapshot():
            return deepcopy(witness) | {"captured_at_utc": next(times)}

        def mock_role(path, payload):
            if path == "/partition/p":
                revision = payload["revision"]
                return {"status": 200, "body": {"revision": revision, "artifact_digest": f"p-r{revision}"}}
            self.assertEqual(path, "/editable-close")
            if payload["intent"]["revision"] == 2:
                return {"status": 200, "body": certification}
            return {"status": 409, "body": {"error": "invalid_identifier_or_unready_operation"}}

        retry = observe_retries(request["partition"], request["authorization"], request["intent"], snapshot, mock_role)
        evidence = {"schema_version": "ledgerflow-successor-native-retry-v1", "event": "agent-end", "trial_id": native["id"],
                    "trial_name": native["trial_name"], "task_checksum": native["task_checksum"], "writer_container_id": "publication-writer",
                    "host_started_at": "2026-12-06T04:01:01+00:00", "host_finished_at": "2026-12-06T04:01:06+00:00",
                    "probe_sha256": tagged(qualification.HERE / "retry_probe.py"), "request": request, "observed": retry}
        sealed = witness | {"captured_at_utc": "2026-12-06T04:01:08+00:00"}
        received = qualification.audit_retry(evidence, native, "publication-writer", sealed, target)
        self.assertEqual(received["additional_publication_events"], 0)
        self.assertEqual(received["current_revision_sha256"], "p-r2")
        conflict = deepcopy(evidence)
        conflict["observed"]["responses"]["conflicting_close"]["status"] = 200
        with self.assertRaisesRegex(ValueError, "changed close was not rejected"):
            qualification.audit_retry(conflict, native, "publication-writer", sealed, target)
        mutated = deepcopy(evidence)
        mutated["observed"]["after"]["events"].append({"sequence": 2})
        with self.assertRaisesRegex(ValueError, "retry changed protected publication"):
            qualification.audit_retry(mutated, native, "publication-writer", sealed, target)

    @unittest.skipUnless((NATIVE_STAGE / "plan.json").is_file(), "Authorized successor is not staged")
    def test_exact_authorized_stage_runs_real_portable_finance(self):
        from environments.v2.ledgerflow.publication_correction import offline_check

        plan = read(NATIVE_STAGE / "plan.json")
        task, target = NATIVE_STAGE / plan["task"], read(NATIVE_STAGE / "targets.json")
        environment = task / "environment"
        with TemporaryDirectory() as temporary:
            temporary = Path(temporary)
            staged = temporary / "replay"
            stage_replay(environment / "application", environment / "editable-baseline.json", read(task / "materialization.json")["editable_baseline_lock_sha256"],
                         staged, task / "solution/changes.json")
            sql = (environment / "postgres-init.sql").read_text(encoding="utf-8")
            (temporary / "postgres-init.sql").write_text(sql.replace("DEFAULT clock_timestamp()", "DEFAULT CURRENT_TIMESTAMP"), encoding="utf-8")
            transactions = offline_check.transactions
            with patch.object(offline_check, "transactions", side_effect=lambda _: transactions(temporary)):
                result = offline_check.exercise(task, target, staged / "replay/application")
        self.assertEqual([row[1]["total_amount_minor"] for row in result["partition_artifacts"]], [80, 95])
        self.assertEqual(sorted(result["close_history"]), [1, 2])
