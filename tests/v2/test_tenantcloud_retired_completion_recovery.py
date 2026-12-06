from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


TOOLS = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/retired-completion-recovery-v2.1"


def from_path(name, file):
    spec = spec_from_file_location(name, TOOLS / file)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


audit = from_path("tenantcloud_worker_provenance_audit", "worker_provenance.py")
evidence = from_path("tenantcloud_worker_provenance_source", "worker_result_evidence.py")


LEASE = {"job_id": "report-unit", "generation": 1, "attempt": 1, "scope_revision": 2, "request_digest": "scope"}
RESULT = {"rows": [{"synthetic_value": "only-present-in-render-result"}], "lease": LEASE}


class TenantCloudRetiredCompletionRecoveryTests(unittest.TestCase):
    def test_worker_records_exact_result_fingerprint_without_input_or_rows(self):
        request = b"synthetic-tested-serialized-input"
        row = evidence.fingerprint(request, 200, LEASE, RESULT)
        self.assertEqual(row["request_digest"], evidence.digest(request))
        self.assertEqual(row["result_digest"], evidence.digest(evidence.canonical_json({"disposition": "rendered", "data": RESULT})))
        self.assertEqual(row["disposition"], "rendered")
        self.assertNotIn(b"only-present-in-render-result", evidence.canonical_json(row))
        self.assertNotIn(request, evidence.canonical_json(row))

    def test_domain_failure_receipt_never_supplies_an_active_result(self):
        failed = evidence.fingerprint(b"synthetic-input", 409, LEASE, {"lease": LEASE, "error": {"code": "fixture-error"}})
        self.assertEqual((failed["disposition"], failed["http_status"]), ("domain_failure", 409))
        with self.assertRaisesRegex(ValueError, "exact typed worker rendering"):
            audit.check_rendered_results([failed], [failed])

    def test_matched_fingerprint_and_affirmative_empty_control(self):
        row = evidence.fingerprint(b"synthetic-input", 200, LEASE, RESULT)
        audit.check_rendered_results([row], [row])
        audit.check_rendered_results([], [])
        with self.assertRaisesRegex(ValueError, "exact typed worker rendering"):
            audit.check_rendered_results([row], [row | {"request_digest": "unbound"}])
        with self.assertRaisesRegex(ValueError, "exact typed worker rendering"):
            audit.check_rendered_results([row, row], [row])

    def test_observed_mount_requires_private_mode_and_protective_flags(self):
        scope = audit.ACTUAL_MOUNT | {"flags": sorted(audit.REQUIRED_FLAGS | {"relatime"})}
        audit.check_mount(scope)
        with self.assertRaisesRegex(ValueError, "journal ownership, mode or protective mount flags"):
            audit.check_mount(scope | {"mode": 0o755})
        with self.assertRaisesRegex(ValueError, "journal ownership, mode or protective mount flags"):
            audit.check_mount(scope | {"flags": ["rw", "nosuid", "nodev"]})

    def test_separate_probe_reads_harbors_original_worker_source_path(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            tests = root / "tests"
            tests.mkdir()
            probe = tests / "probe.py"
            probe.write_bytes((TOOLS.parent / "native/probe.py").read_bytes())
            (root / "task.toml").write_text('''
artifacts = [{source="/vault/storage-observer.json", service="storage-observer", destination="evidence/storage-observer.json"}]
[task]
name = "parent"
[verifier]
environment_mode = "separate"
[[verifier.collect]]
service = "storage-observer"
command = "collect"
''', encoding="utf-8")
            audit.wire_transport(root, "parent")
            source_path = root / "vault" / "native-debug.json"
            worker_path = root / "isolated-export" / "worker-result.json"
            for path, content in ((source_path, b'{"diagnostic_scope":"synthetic-test"}'),
                                  (worker_path, b'{"rows":[]}')):
                path.parent.mkdir(parents=True)
                path.write_bytes(content)
            logs = root / "logs"
            code = probe.read_text(encoding="utf-8").replace("/vault/native-debug.json", source_path.as_posix())
            code = code.replace(audit.EXPORTED, worker_path.as_posix()).replace("/logs/verifier", logs.as_posix())
            with patch("urllib.request.urlopen", return_value=StringIO("{}")):
                exec(compile(code, str(probe), "exec"), {})
            diagnosis = json.loads((logs / "probe-diagnostics.json").read_bytes())
            self.assertEqual(diagnosis["original_source_sha256"], {"worker-result": audit.digest(worker_path)})
