from pathlib import Path
from types import SimpleNamespace
import unittest

from qualification.v2.ledgerflow_conservation_grade import UnchangedAccounting, reproduce


class LedgerFlowConservationReproductionTests(unittest.TestCase):
    def test_reconstruction_refuses_a_foreign_replay_before_reading_any_files(self):
        replay = SimpleNamespace()
        enrollment = UnchangedAccounting(replay, Path("selected"), Path("not-read.json"), "unread-hash")
        with self.assertRaisesRegex(ValueError, "same enrolled no-bundle native replay"):
            reproduce(enrollment, SimpleNamespace(ordinary_files={}), object(), b"unchanged", None, None, Path("selected/environment/dataset"))

    def test_reconstruction_does_not_execute_a_submitted_replacement(self):
        replay = SimpleNamespace()
        enrollment = UnchangedAccounting(replay, Path("selected"), Path("not-read.json"), "unread-hash")
        with self.assertRaisesRegex(ValueError, "same enrolled no-bundle native replay"):
            reproduce(enrollment, SimpleNamespace(ordinary_files={"changes.json": "submitted"}), replay, b"unchanged", None, None,
                      Path("selected/environment/dataset"))
