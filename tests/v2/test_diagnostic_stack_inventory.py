from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_safety_gym.release import dump_json, inventory
from qualification.v2.diagnostic_stack_inventory import category, compose_inventory, count_files, fingerprint, native_join


class DiagnosticStackInventoryTests(unittest.TestCase):
    def test_regular_file_categories_do_not_inflate_authored_modules(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = {
                "environment/runtime/gateway.py": "authored_environment_code",
                "environment/vendor/supabase/db/bootstrap.sql": "upstream_vendor",
                "environment/dataset/feed/2026-10.json": "fixture_and_retained_inputs",
                "environment/wheels/psycopg.whl": "upstream_binary_dependencies",
                "steps/phase/tests/private/input.json": "fixture_and_retained_inputs",
                "steps/phase/tests/isolated-replay/runtime/science.py": "authored_verification_and_replay",
                "tests/bundle/site-packages/pkg/module.py": "bundled_verifier_dependencies",
                "tests/bundle/qualification/grader.py": "authored_verification_and_replay",
                "solution/entry.py": "reference_implementation",
                "environment/Dockerfile": "configuration_contract_and_metadata",
            }
            for name, expected in names.items():
                item = root / name
                item.parent.mkdir(parents=True, exist_ok=True)
                item.write_bytes(b"x\n")
                self.assertEqual(category(name), expected)
            totals = count_files(root, inventory(root))
            self.assertEqual(sum(row["count"] for row in totals.values()), len(names))
            self.assertEqual(totals["authored_environment_code"]["bytes"], 2)
            self.assertEqual(totals["bundled_verifier_dependencies"]["count"], 1)

    def test_compose_counts_definitions_and_distinguishes_optional_profile(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "compose.yaml"
            path.write_bytes(b"services:\n")
            document = {"services": {"setup": {"image": "setup"}, "main": {"depends_on": {"setup": {"condition": "service_completed_successfully"}}},
                                     "debug": {"profiles": ["debug"], "depends_on": ["main"]}}}
            measured = compose_inventory(path, document)
            self.assertEqual(measured["service_definition_count"], 3)
            self.assertEqual(measured["default_service_definition_count"], 2)
            self.assertEqual(measured["services"]["main"]["success_prerequisites"], ["setup"])
            with self.assertRaisesRegex(ValueError, "Undefined service dependency"):
                compose_inventory(path, {"services": {"main": {"depends_on": ["absent"]}}})
            with self.assertRaisesRegex(ValueError, "includes require separate inventory"):
                compose_inventory(path, document | {"include": ["unknown.yml"]})

    def test_native_join_rejects_other_lock_and_changed_result(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            trace = root / "trials/example"
            result = trace / "result.json"
            lock = trace / "lock.json"
            checksum = "a" * 64
            lock_digest = "sha256:" + "b" * 64
            identity = {"native_task_checksum": "sha256:" + checksum, "native_content_sha256": lock_digest}
            original = {"id": "observed-trial", "finished_at": "2026-12-06T00:00:00Z", "exception_info": None, "task_checksum": checksum}
            dump_json(result, original)
            dump_json(lock, {"task": {"type": "local", "digest": lock_digest}})
            expected = fingerprint(result)
            self.assertEqual(native_join(root, identity, "observed-trial", expected)["native_result_sha256"], expected)
            dump_json(result, original | {"untrusted_change": True})
            with self.assertRaisesRegex(ValueError, "Retained bytes differ"):
                native_join(root, identity, "observed-trial", expected)
            dump_json(lock, {"task": {"type": "local", "digest": "sha256:" + "d" * 64}})
            with self.assertRaisesRegex(ValueError, "differently bound"):
                native_join(root, identity, "observed-trial", None)


if __name__ == "__main__":
    unittest.main()
