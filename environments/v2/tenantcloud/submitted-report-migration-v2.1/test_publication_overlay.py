"""Verify installed CSV metadata reaches the actual private Storage upload."""

import ast
import unittest
from unittest.mock import Mock

from publication_overlay import derive
from stage import PARENT


class PublicationOverlay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parent = (PARENT / "environment/trusted/render_handoff.py").read_bytes()
        cls.replay = derive(cls.parent).decode("utf-8")
        tree = ast.parse(cls.replay)
        helper, = [item for item in tree.body if isinstance(item, ast.FunctionDef) and item.name == "registered_csv_media_type"]
        namespace = {}
        exec(compile(ast.Module(body=[helper], type_ignores=[]), "<pinned-publication-consumer>", "exec"), namespace)
        cls.lookup = staticmethod(namespace[helper.name])

    def test_media_comes_from_active_registered_representation(self):
        cursor = Mock()
        cursor.fetchone.return_value = (2, "text/csv")
        self.assertEqual(self.lookup(cursor, "rows_and_csv"), "text/csv")
        self.assertEqual(cursor.execute.call_args.args[1], ("rows_and_csv",))
        authority = self.replay.index('verdict = controller.authority(cursor, actor, org, scope, scope["representation"], identifier)')
        fetch = self.replay.index('media_type = registered_csv_media_type(cursor, scope["representation"])')
        upload = self.replay.index("body=artifact, media=media_type)")
        self.assertLess(authority, fetch)
        self.assertLess(fetch, upload)

    def test_absent_or_wrong_registration_fails_closed(self):
        cursor = Mock()
        for row in (None, (2, None), (2, "application/json"), (1, "text/csv")):
            with self.subTest(row=row), self.assertRaises(ValueError):
                cursor.fetchone.return_value = row
                self.lookup(cursor, "rows_and_csv")


if __name__ == "__main__":
    unittest.main()
