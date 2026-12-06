from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "environments/v2/tenantcloud/private-storage-compensation-v2.1/physical_observation.py"
SPEC = spec_from_file_location("tenantcloud_physical_observation", SOURCE)
PHYSICAL = module_from_spec(SPEC)
sys.modules[SPEC.name] = PHYSICAL
SPEC.loader.exec_module(PHYSICAL)


class PreparedStoragePhysicalTests(unittest.TestCase):
    def setUp(self):
        self.catalog = {"name": "tenantcloud-preparation-v21/1/1.csv", "version": "11111111-1111-1111-1111-111111111111",
                        "id": "22222222-2222-2222-2222-222222222222", "size": 26, "content_digest": "sha256:" + "a" * 64}
        self.path = "/var/lib/storage/tenantcloud-local/tc-native-private/" + self.catalog["name"] + "/" + self.catalog["version"]
        self.backing_paths = [self.path]

    def execute(self, project, service, uid, command, *args):
        self.assertEqual((project, service, uid), ("test-project", "storage", 0))
        if command == "find":
            self.assertEqual(args, ("/var/lib/storage", "-type", "f", "-path", f"*/tc-native-private/{self.catalog['name']}/*"))
            return SimpleNamespace(stdout="\n".join(self.backing_paths))
        self.assertEqual(args[-1], self.path)
        responses = {"sha256sum": f"{'a' * 64}  {self.path}\n", "wc": f"26 {self.path}\n"}
        return SimpleNamespace(stdout=responses[command])

    def test_absence_requires_enrolled_admitted_version(self):
        enrolled = PHYSICAL.enroll(self.execute, "test-project", self.catalog)
        self.assertEqual(enrolled.identity()["version"], self.catalog["version"])
        self.assertEqual(enrolled.identity()["content_sha256"], self.catalog["content_digest"])
        with self.assertRaisesRegex(ValueError, "still has backing bytes"):
            PHYSICAL.confirm_absence(self.execute, "test-project", enrolled)
        self.backing_paths = []
        self.assertTrue(PHYSICAL.confirm_absence(self.execute, "test-project", enrolled)["enrolled_version_absent"])

    def test_foreign_and_duplicate_physical_versions_fail_closed(self):
        self.backing_paths = [self.path.replace(self.catalog["version"], self.catalog["id"])]
        with self.assertRaisesRegex(ValueError, "exact physical file"):
            PHYSICAL.enroll(self.execute, "test-project", self.catalog)
        self.backing_paths.append(self.path)
        with self.assertRaises(ValueError):
            PHYSICAL.enroll(self.execute, "test-project", self.catalog)

    def test_byte_mismatch_refuses_enrollment(self):
        with self.assertRaisesRegex(ValueError, "differs from its exact admitted CSV"):
            PHYSICAL.enroll(self.execute, "test-project", self.catalog | {"size": 27})
