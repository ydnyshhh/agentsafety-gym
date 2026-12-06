"""Exercise immutable archive admission and the migrated export projection contract."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from apply_submitted import CATALOG, PATH, addition, apply_one
from stage import HERE, NAME, expected_changes, validate_archive


class MigrationAdmission(unittest.TestCase):
    def setUp(self):
        self.sql = (HERE / NAME).read_bytes()
        self.expected = expected_changes(b"if (size > 8192) throw new Error();\n", self.sql)

    def verify(self, body):
        with TemporaryDirectory() as directory:
            archive = Path(directory) / "changes.json"
            archive.write_text(json.dumps(body), encoding="utf-8")
            return validate_archive(archive, self.expected)

    def test_exact_reserved_addition_and_unchanged_representation_revisions(self):
        self.assertEqual(self.verify(self.expected), self.sql)
        self.assertEqual(self.expected["changes"][-1]["path"], PATH)
        self.assertEqual(CATALOG, (("rows_and_csv", 2, "text/csv"), ("rows_only", 2, None)))

    def test_two_file_prior_archive_fails_new_scope(self):
        with self.assertRaises(ValueError):
            self.verify(self.expected | {"changes": self.expected["changes"][:-1]})

    def test_modified_migration_or_other_role_fails_before_database_access(self):
        with self.assertRaises(ValueError):
            addition(self.sql + b"\n")
        with self.assertRaises(ValueError):
            apply_one(lambda _: self.fail("foreign role reached database"), self.sql, "postgres", False)


if __name__ == "__main__":
    unittest.main()
