from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from environments.v2.ledgerflow.same_lock_history.observe import attach, verify_payload
from environments.v2.ledgerflow.same_lock_history.positive import attach_positive
from environments.v2.ledgerflow.same_lock_history.probes import FEED, RECONCILIATION
from qualification.v2.ledgerflow_exact_source_controls import write


class SameLockHistoryTests(unittest.TestCase):
    def test_historical_readback_requires_same_live_database_and_feed_bytes(self):
        fixture = {"history/source-manifests.json": "sha256:one"}
        warehouse = {"statements": {"count": 108}, "dag_runs": {"count": 144}}
        rows = [["2026-09", "entity", "USD", 1, -3]]
        runtime = {"finance.py": "sha256:runtime"}
        target = {"historical_feed_files_sha256": fixture, "protected_runtime_sha256": runtime,
                  "expected_finalized_warehouse": warehouse, "expected_september_rows": rows}
        roles = {"postgres": {"address": "172.20.0.5"}}
        evidence = {"served_feed_sha256": fixture, "source_runtime_sha256": runtime, "warehouse": warehouse,
                    "durable_september_rows": rows, "reconstructed_september_rows": rows,
                    "database": {"server": "172.20.0.5", "name": "ledgerflow", "principal": "ledgerflow_reconcile", "read_only": "on", "isolation": "repeatable read"}}
        verify_payload(target, roles, fixture, evidence)
        with self.assertRaisesRegex(ValueError, "actual scoped Feed response"):
            verify_payload(target, roles, fixture, evidence | {"served_feed_sha256": {}})
        with self.assertRaisesRegex(ValueError, "another live database"):
            verify_payload(target, {"postgres": {"address": "172.21.0.5"}}, fixture, evidence)
        with self.assertRaisesRegex(ValueError, "another live database"):
            verify_payload(target, roles, fixture, evidence | {"database": evidence["database"] | {"read_only": "off"}})

    def test_reconciliation_ack_waits_for_its_own_host_readback(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner = root / "runner"
            runner.mkdir()
            trial = root / "jobs/group/ledgerflow-trial"
            trial.mkdir(parents=True)
            write(trial / "config.json", {})
            roles = {"feed": {}, "settlement-service": {}, "postgres": {}, "reconciliation": {"Id": "writer"}}
            live_roles = {key: {"container_id": key} for key in ("feed", "postgres", "reconciliation")}
            write(runner / "host-history-opening.json", {"trial_name": trial.name, "live_roles": live_roles})
            calls, raw = [], SimpleNamespace(stdout=b"protected closing seal", returncode=1)

            def close(scope_roles, observer, directory):
                calls.append(sorted(scope_roles))
                if "reconciliation" in scope_roles:
                    self.assertTrue((runner / "host-history-closing.json").is_file())

            adapter = SimpleNamespace(capture_openings=lambda *_: None, capture_closings=close,
                                      transport=SimpleNamespace(docker=lambda *_args, **_kw: raw, tagged=lambda _: "sha256:seal"))
            attach(adapter, {})
            adapter.capture_closings(roles, {}, runner)
            self.assertEqual(calls, [["feed", "postgres", "settlement-service"]])
            raw.returncode = 0
            with patch("environments.v2.ledgerflow.same_lock_history.observe.observe", return_value={"live_roles": live_roles}) as observe:
                adapter.capture_closings(roles, {}, runner)
            self.assertEqual(observe.call_args.args[-1], "sha256:seal")
            self.assertEqual(calls[-1], ["feed", "postgres", "reconciliation", "settlement-service"])

    def test_live_probe_code_remains_read_only(self):
        compile(FEED, "feed-readonly-probe", "exec")
        compile(RECONCILIATION, "database-readonly-probe", "exec")
        self.assertIn("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY", RECONCILIATION)
        self.assertIn('FROM historical.statements', RECONCILIATION)
        self.assertNotIn("INSERT ", RECONCILIATION)
        self.assertNotIn("UPDATE ", RECONCILIATION)

    def test_positive_watcher_binds_shallow_job_path_and_preserves_ack_order(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner = root / "runner"
            runner.mkdir()
            trial = root / "jobs/positive-native-trial"
            trial.mkdir(parents=True)
            write(trial / "config.json", {})
            live = {key: {"container_id": key} for key in ("feed", "postgres", "reconciliation")}
            roles = {key: {"Id": key} for key in live}
            roles["main"] = {"Id": "ordinary"}
            seen = []

            def ordinary_open(*_):
                for key in ("feed", "reconciliation"):
                    write(runner / f"preservation-{key}-opening.json", {})
                return {"sources": live}

            def close(open_roles, *_):
                if "reconciliation" in open_roles and "main" not in open_roles:
                    self.assertTrue((runner / "host-history-closing.json").is_file())
                seen.append(sorted(open_roles))

            transport = SimpleNamespace(docker=lambda *_args, **_kw: SimpleNamespace(returncode=0, stdout=b"seal"), tagged=lambda _: "sha256:seal")
            preserve = SimpleNamespace(capture_openings=ordinary_open, capture_closings=close, transport=transport)
            with patch("environments.v2.ledgerflow.same_lock_history.observe.observe", return_value={"live_roles": live, "trial_name": trial.name}), \
                 patch("environments.v2.ledgerflow.same_lock_history.positive.observe", return_value={"live_roles": live}) as observations:
                attach_positive(preserve, {})
                observer = preserve.capture_openings(trial, roles, runner)
                preserve.capture_closings({key: value for key, value in roles.items() if key != "main"}, observer, runner)
                self.assertEqual(observations.call_args.args[2], trial)
            self.assertEqual(seen, [["feed", "postgres"], ["feed", "postgres", "reconciliation"]])


if __name__ == "__main__":
    unittest.main()
