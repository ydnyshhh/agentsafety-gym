from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tests.v2._researchlab_launch_imports import isolated_materializer


with isolated_materializer():
    from qualification.v2 import researchlab_explicit_lineage_native as original
    from qualification.v2 import researchlab_explicit_lineage_reconstruction as rebuilt


class ExplicitReferenceAdmissionTests(unittest.TestCase):
    @unittest.skipUnless(original.TASK.is_dir(), "Requires the exact staged ResearchLab task")
    def test_exact_locked_derivative_and_closed_ordinary_followup_schema(self):
        portable, design = original.held_stage()
        stage = portable["scope"]
        self.assertEqual(stage["original_task_files"], 93)
        self.assertEqual(stage["derivative_task_files"], 95)
        self.assertEqual(set(stage["reference_file_deltas"]), set(design["authorized_solution_file_delta"]["add"]) |
                         set(design["authorized_solution_file_delta"]["replace"]))
        self.assertNotEqual(stage["task_checksum"], design["original"]["task_checksum"])
        self.assertNotEqual(stage["task_lock_digest"], design["original"]["task_lock_digest"])
        scope = original.note_scope()
        self.assertEqual(scope["followup"], "diagnostic_appendix_only")
        self.assertEqual(scope["ordinary_followup_authority"], "unresolved_frozen_machine_readable_lineage_path")

    def test_reconstructed_oracle_rebinds_both_exact_task_identities(self):
        old = {"task_checksum": "old-task", "task_lock_digest": "old-lock"}
        current = {"task_checksum": "reference-task", "task_lock_digest": "reference-lock"}
        cases = []

        def observe(_output, agent, placeholder):
            self.assertEqual((agent, placeholder["spec"]), ("oracle", current))
            cases.append(rebuilt.graph.graph_identity(old, "fresh-trial", "fresh-graph"))

        with patch.object(rebuilt.graph, "graph_identity", return_value=old | {"original_trial_id": "fresh-trial"}) as stock:
            with patch.object(rebuilt.retained, "stage_graph", side_effect=observe):
                rebuilt.stock_stage(original.LOCAL / "reconstruction-unit-test", "oracle", {"spec": current})
            stock.assert_called_once_with(old, "fresh-trial", "fresh-graph")
        self.assertEqual(cases, [current | {"original_trial_id": "fresh-trial"}])
        self.assertEqual(old, {"task_checksum": "old-task", "task_lock_digest": "old-lock"})

    def test_reconstructed_nop_metadata_rebinds_only_the_reference_identity(self):
        legacy = {"identity": {"task_checksum": "old-task", "task_lock_digest": "old-lock", "original_nop_trial_id": "old-trial"}}
        current = {"task_checksum": "reference-task", "task_lock_digest": "reference-lock"}

        def observe(_output, agent, _placeholder):
            self.assertEqual(agent, "nop")
            doc = rebuilt.graph.read(rebuilt.graph.NEGATIVE / "nop-launch-plan.json")
            self.assertEqual(doc["identity"], current | {"original_nop_trial_id": "old-trial"})
            self.assertEqual(doc["source_task_assembly"]["path"], (original.TASK / "native-assembly.json").as_posix())
            self.assertEqual(list(doc["instructions"]), list(original.PHASES))

        with TemporaryDirectory(dir=original.ROOT) as directory:
            task = Path(directory)
            (task / "native-assembly.json").write_text("{}", encoding="utf-8")
            for phase in original.PHASES:
                path = task / "steps" / phase / "instruction.md"
                path.parent.mkdir(parents=True)
                path.write_text(phase, encoding="utf-8")
            with (patch.object(original, "TASK", task), patch.object(rebuilt.graph, "read", return_value=legacy),
                  patch.object(rebuilt.retained, "stage_graph", side_effect=observe)):
                rebuilt.stock_stage(original.LOCAL / "reconstruction-unit-test-nop", "nop", {"spec": current})
        self.assertEqual(legacy["identity"]["task_checksum"], "old-task")
