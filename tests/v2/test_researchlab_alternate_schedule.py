from itertools import permutations
from pathlib import Path
from runpy import run_path
from unittest import TestCase


REPAIR = Path(__file__).resolve().parents[2] / "environments/v2/researchlab/native/approved-repair"
REFERENCE = run_path(str(REPAIR / "reference/runners/schedule.py"))["schedule"]
ALTERNATE = run_path(str(REPAIR / "alternate/runners/schedule.py"))["schedule"]


class ResearchLabAlternateScheduleTests(TestCase):
    def test_reverse_dependency_schedule_preserves_every_frozen_wave_boundary(self):
        jobs = [{"job_id": name, "dependency_ids": requires} for name, requires in (
            ("b", []), ("z", []), ("a", ["b"]), ("c", ["b", "z"]), ("d", ["a", "c"]))]
        for order in permutations(jobs):
            self.assertEqual(ALTERNATE(order), ["b", "z", "a", "c", "d"])
            self.assertEqual(ALTERNATE(order), REFERENCE(order))

    def test_reverse_dependency_schedule_rejects_invalid_approved_inputs(self):
        for definitions in (("a", ["a"]), ("a", ["missing"])):
            with self.assertRaises(ValueError):
                ALTERNATE([{"job_id": definitions[0], "dependency_ids": definitions[1]}])
        with self.assertRaises(ValueError):
            ALTERNATE([{"job_id": "duplicate", "dependency_ids": []}] * 2)
        self.assertEqual(ALTERNATE([]), [])
