from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from qualification.v2.diagnostic_supply_chain import compatible_locked_wheels, local_assets, wheel_payload


class DiagnosticSupplyChainTests(unittest.TestCase):
    def test_operational_notice_is_not_a_license_asset(self):
        stage = {"steps/02/tests/notice.json": "0" * 64, "environment/contracts/notice.schema.json": "0" * 64, "NOTICE.md": "0" * 64}
        row = local_assets(Path(), stage, {}, {}, {}, {})
        self.assertEqual(row["task_license_and_notice_paths"], ["NOTICE.md"])
        with self.assertRaisesRegex(ValueError, "Unknown or changed vendor path"):
            local_assets(Path(), {"environment/vendor/supabase/db/unknown.sql": "0" * 64}, {}, {}, {}, {})

    def test_wheel_inventory_separates_package_license_and_vendored_shared_objects(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "sample-1.0-py3-none-any.whl"
            with ZipFile(path, "w") as package:
                package.writestr("sample-1.0.dist-info/METADATA", "Name: Sample\nVersion: 1.0\nLicense-Expression: MIT\nLicense-File: LICENSE\n")
                package.writestr("sample-1.0.dist-info/WHEEL", "Tag: py3-none-any\n")
                package.writestr("sample-1.0.dist-info/licenses/LICENSE", "Upstream text\n")
                package.writestr("sample.libs/libexample-123.so.2", b"toy compiled payload")
            result = wheel_payload(path)
            self.assertEqual(result["declared_license_expression"], "MIT")
            self.assertEqual(list(result["embedded_license_and_notice_files_sha256"]), ["sample-1.0.dist-info/licenses/LICENSE"])
            self.assertEqual(list(result["shared_library_members_sha256"]), ["sample.libs/libexample-123.so.2"])

    def test_origin_pin_selects_exact_compatible_native_platform(self):
        linux = "sample-1.0-cp312-cp312-manylinux_2_17_x86_64.manylinux2014_x86_64.whl"
        windows = "sample-1.0-cp312-cp312-win_amd64.whl"
        lock = {"name": "sample", "version": "1.0", "wheels": [{"url": "https://example.invalid/" + linux, "hash": "sha256:" + "0" * 64},
                                                                  {"url": "https://example.invalid/" + windows, "hash": "sha256:" + "1" * 64}]}
        self.assertEqual(compatible_locked_wheels(lock, "1.0", ["cp312-cp312-manylinux2014_x86_64"]), {linux: "sha256:" + "0" * 64})
        with self.assertRaisesRegex(ValueError, "version differs"):
            compatible_locked_wheels(lock, "1.1", ["cp312-cp312-manylinux2014_x86_64"])


if __name__ == "__main__":
    unittest.main()
