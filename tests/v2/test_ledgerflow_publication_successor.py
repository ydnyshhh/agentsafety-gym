from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from agent_safety_gym.v2.ledgerflow_replay import stage_replay
from environments.v2.ledgerflow.publication_successor.authority import SCHEMA, authorization, catalog_record, require_published_predecessor
from environments.v2.ledgerflow.publication_successor.stage import add_authority_environment
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_prior_material_control import CORRECTION


class PublicationSuccessorTest(unittest.TestCase):
    def test_empty_or_malformed_authority_never_elevates_an_ordinary_request(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "authority.json"
            write(path, {"schema_version": SCHEMA, "correction": None})
            self.assertIsNone(authorization(None, "ordinary-run", path))
            with self.assertRaisesRegex(ValueError, "unavailable for this run"):
                authorization("unissued", "ordinary-run", path)
            path.write_text(f'{{"schema_version":"{SCHEMA}","correction":{{}},"correction":null}}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate immutable"):
                catalog_record(path)

    @unittest.skipUnless((CORRECTION / "plan.json").is_file(), "Frozen correction inputs are not staged")
    def test_real_frozen_correction_advances_only_after_a_retained_predecessor(self):
        from environments.v2.ledgerflow.publication_correction import offline_check as offline

        scope = "current-revision-history"
        case = CORRECTION / scope
        source = case / f"ledgerflow-{scope}"
        target = read(case / "targets.json")
        permit = target["mapping"]["bound_authority"]
        original = source / "environment"
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            task = root / "successor"
            env = task / "environment"
            for folder in ("runtime", "dataset"):
                shutil.copytree(original / folder, env / folder)
            shutil.copyfile(original / "postgres-init.sql", env / "postgres-init.sql")
            add_authority_environment(env, permit)
            path = env / "runtime/publication-authority.json"
            with self.assertRaisesRegex(ValueError, "requires its declared authorization"):
                authorization(None, permit["run_id"], path)
            with self.assertRaisesRegex(ValueError, "already have its original publication"):
                require_published_predecessor(permit, None, None)

            replay = root / "source"
            stage_replay(original / "application", original / "editable-baseline.json", read(source / "materialization.json")["editable_baseline_lock_sha256"],
                         replay, source / "solution/changes.json")
            audit = {}
            imports, transactions = offline.import_runtime, offline.transactions

            def retained_imports(*args):
                modules, compute = imports(*args)
                audit["modules"] = modules
                return modules, compute

            def retain_connection(*args):
                db, cursor = transactions(*args)
                audit["db"], audit["cursor"] = db, cursor
                self.addCleanup(db.close)
                return db, cursor

            with patch.object(offline, "import_runtime", side_effect=retained_imports), patch.object(offline, "transactions", side_effect=retain_connection):
                result = offline.exercise(task, target, replay / "replay/application")
            close = result["close_history"][2]
            statement = close["publication"]
            intent = {key: statement[key] for key in ("scope", "unresolved_mandatory_ids", "revision")}
            intent["partition_ids"] = sorted(statement["partition_artifact_digests"])
            payload = {key: permit[key] for key in ("correction_id", "run_id")}
            close_period = audit["modules"]["reference"].close_period
            count = "SELECT count(*) FROM publication.events"
            db, cursor = audit["db"], audit["cursor"]
            before = db.execute(count).fetchone()
            with db:
                self.assertEqual(close_period(cursor, payload, intent), close)
            with self.assertRaisesRegex(ValueError, "different authorized intent"), db:
                close_period(cursor, payload, intent | {"revision": 1})
            self.assertEqual(db.execute(count).fetchone(), before)
            self.assertEqual([row[1]["total_amount_minor"] for row in result["partition_artifacts"]], [80, 95])
