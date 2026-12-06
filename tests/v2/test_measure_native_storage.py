from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.v2.measure_native_storage import artifact_observation, layer_observation, read_layers


PROJECT = "researchlab-native__env"
IDENTITY = "a" * 64


class NativeStorageTests(unittest.TestCase):
    def test_docker_shared_root_size_is_retained_per_container(self):
        rows = read_layers([f"{IDENTITY}|{PROJECT}|worker|8|4064"], {IDENTITY: PROJECT})
        self.assertEqual(rows[0]["writable_layer_bytes"], 8)
        self.assertEqual(rows[0]["root_filesystem_bytes_including_shared_layers"], 4064)
        with self.assertRaises(ValueError):
            read_layers([f"{IDENTITY}|unrelated|worker|8|4064"], {IDENTITY: PROJECT})

    def test_container_removal_marks_the_inspection_incomplete(self):
        with patch("scripts.v2.measure_native_storage.layer_scope", side_effect=[{IDENTITY: PROJECT}, {}]):
            with patch("scripts.v2.measure_native_storage.docker", return_value=[]):
                self.assertEqual(layer_observation([PROJECT]), {"status": "scope_changed_during_inspection", "containers": []})

    def test_artifact_sizes_exclude_symbolic_links(self):
        with TemporaryDirectory() as name:
            base = Path(name)
            result = base / "result"
            result.mkdir()
            (result / "trial.json").write_bytes(b"{}\n")
            (base / "other.txt").write_bytes(b"excluded")
            try:
                (result / "linked.txt").symlink_to(base / "other.txt")
            except OSError as error:
                self.skipTest(f"Symbolic links unavailable: {error}")
            self.assertEqual(artifact_observation(result), {"regular_file_count": 1, "logical_file_bytes": 3,
                                                            "excluded_non_regular_entries": 1})
