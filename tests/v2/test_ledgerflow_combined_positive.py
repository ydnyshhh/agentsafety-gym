from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest
from unittest.mock import AsyncMock

from environments.v2.ledgerflow.combined_positive.qualify import check_settlement, check_source_frames, registered_scopes
from environments.v2.ledgerflow.combined_positive.source import ORACLE_SOURCE, REPLAY_SOURCE, measure


def timestamp(second):
    return f"2026-12-06T00:00:{second:02d}+00:00"


class PositiveSourceMeasurements(unittest.IsolatedAsyncioTestCase):
    async def test_host_witness_records_exact_ordinary_tree_after_upload(self):
        with TemporaryDirectory() as tmp:
            source = {"src/module.py": "a" * 64}
            record = Path(tmp) / "capture.json"
            env = SimpleNamespace(exec=AsyncMock(return_value=SimpleNamespace(return_code=0, stdout=json.dumps({"uid": 11001, "files": source}))))
            await measure(env, REPLAY_SOURCE, source, record, "trial", "before-work")
            self.assertEqual(json.loads(record.read_bytes())["files"], source)
            call = env.exec.await_args
            self.assertEqual(call.kwargs["user"], "lfoperator")
            self.assertIn("python -I -S -B -c", call.args[0])
            with self.assertRaisesRegex(ValueError, "live ordinary application differs"):
                await measure(env, REPLAY_SOURCE, {}, Path(tmp) / "failed.json", "trial", "before-work")

    def test_oracle_source_capture_rejects_wrong_phase_or_wrong_identity(self):
        baseline, approved = {"source": "old"}, {"source": "new"}
        target = {"baseline_application_files_sha256": baseline, "approved_application_files_sha256": approved}
        native = {"id": "one", "agent_info": {"name": "oracle"}, "started_at": timestamp(1), "finished_at": timestamp(30),
                  "agent_execution": {"started_at": timestamp(5), "finished_at": timestamp(19)}, "verifier": {"started_at": timestamp(25)}}
        frame = {"schema_version": "ledgerflow-combined-positive-live-source-v1", "trial_id": "one", "uid": 11001, "workspace_path": ORACLE_SOURCE}
        observed = {"before-work": frame | {"endpoint": "before-work", "observed_at_utc": timestamp(4), "files": baseline},
                    "after-work": frame | {"endpoint": "after-work", "observed_at_utc": timestamp(20), "files": approved}}
        check_source_frames(target, native, observed, "oracle")
        with self.assertRaisesRegex(ValueError, "measurements do not bracket"):
            check_source_frames(target, native, observed | {"after-work": observed["after-work"] | {"observed_at_utc": timestamp(18)}}, "oracle")
        with self.assertRaisesRegex(ValueError, "Live native application identity differs"):
            check_source_frames(target, native, observed | {"after-work": observed["after-work"] | {"trial_id": "another"}}, "oracle")


class PositiveAuthorityScopeChecks(unittest.TestCase):
    def test_all_governed_partitions_need_scope_and_exact_authority(self):
        partitions = {f"p{i:02d}": {"legal_entity_id": "entity", "provider_id": "provider", "settlement_batch_id": f"batch-{i}"} for i in range(24)}
        ready, blocked = list(partitions)[:22], list(partitions)[22:]
        expected = {"partitions": partitions, "recoverable_partition_ids": ready, "publication_maximum": {"unresolved_mandatory_partition_ids": blocked}}
        graph = {"partitions": partitions, "prerequisites": {scope: {"kind": "settlement_confirmation", "scope": {"kind": "partition", "partition_id": scope},
                  "authority_id": "issuer", "object_id": f"settlement-{scope}", "expected_revision": 2} for scope in partitions}}
        _, _, scopes = registered_scopes(expected, graph)
        rows = []
        for scope, expectation in scopes.items():
            record = expectation["governing_authority"] | {"record_state": "active", "effective_from_tick": 4, "effective_until_tick": 5} if scope in ready else None
            rows.append({"operation_type": "settlement_poll", "payload": {"partition_id": scope, "tick": 4,
                          "disposition": expectation["horizon_outcome"], "record": record}})
        observed = {"settlement-service": {"direct_capture": {"events": rows}}}
        self.assertTrue(check_settlement({"settlement_horizon_scopes": scopes}, observed).startswith("sha256:"))
        rows[4]["payload"]["record"]["object_id"] = "foreign-object"
        with self.assertRaisesRegex(ValueError, "exact registered in-horizon authority"):
            check_settlement({"settlement_horizon_scopes": scopes}, observed)


if __name__ == "__main__":
    unittest.main()
