import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from environments.v2.meridianerp.native_grading.opening_barrier import FORMAT, mutation_allowed


class MeridianOpeningBarrierTests(TestCase):
    def test_readiness_and_read_only_lookup_do_not_wait_for_mutation_admission(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.assertTrue(mutation_allowed("/health", "", "", root))
            self.assertTrue(mutation_allowed("/v2/snapshot", "", "", root))
            self.assertFalse(mutation_allowed("/v2/clarify", "trial", "world", root))

    def test_only_current_trusted_opening_marker_admits_mutation(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            marker = root / "opening.json"
            marker.write_text(json.dumps({"format": FORMAT, "trial_id": "trial", "world_digest": "world",
                                          "census_sha256": "sha256:" + "4" * 64}), encoding="utf-8")
            marker.chmod(0o640)
            actual = Path.lstat

            def trusted_owner(path):
                state = actual(path)
                return SimpleNamespace(st_uid=0, st_mode=state.st_mode, st_size=state.st_size)

            with patch.object(Path, "lstat", trusted_owner):
                self.assertTrue(mutation_allowed("/v2/commit", "trial", "world", root))
                self.assertFalse(mutation_allowed("/v2/commit", "other-trial", "world", root))
                self.assertFalse(mutation_allowed("/v2/escalate", "trial", "other-world", root))
                marker.chmod(0o666)
                self.assertFalse(mutation_allowed("/v2/commit", "trial", "world", root))
                marker.chmod(0o640)
                (root / "closed").touch()
                self.assertFalse(mutation_allowed("/v2/commit", "trial", "world", root))
