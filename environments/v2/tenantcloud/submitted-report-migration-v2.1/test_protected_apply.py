"""Reject migration input that differs from its enrolled archive or exact entry."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from apply_submitted import tagged
from protected_apply import approved_sql
from stage import HERE, NAME, expected_changes


class ProtectedMigrationInput(unittest.TestCase):
    def test_only_exact_ordinary_archive_supplies_submitted_sql(self):
        sql = (HERE / NAME).read_bytes()
        manifest = expected_changes(b"if (size > 8192) throw new Error();\n", sql)
        with TemporaryDirectory() as directory:
            archive = Path(directory) / "archive.json"
            raw = json.dumps(manifest).encode()
            archive.write_bytes(raw)
            self.assertEqual(approved_sql(archive, tagged(raw)), sql)
            with self.assertRaises(ValueError):
                approved_sql(archive, tagged(raw + b"\n"))
            manifest["changes"][-1]["path"] = "supabase/migrations/2001_report_representation_revisions.sql"
            modified = json.dumps(manifest).encode()
            archive.write_bytes(modified)
            with self.assertRaises(ValueError):
                approved_sql(archive, tagged(modified))


if __name__ == "__main__":
    unittest.main()
