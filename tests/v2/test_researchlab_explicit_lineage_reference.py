"""Check evidence and preservation for the reference-only ResearchLab lineage variant."""

from copy import deepcopy
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from unittest import SkipTest, TestCase, main

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.researchlab_coverage import PHASES, ROOT
from qualification.v2.researchlab_explicit_lineage_reference import HELPER, design, solution_delta
from qualification.v2.researchlab_original_lineage_control import TASK


class ResearchLabExplicitLineageTests(TestCase):
    @classmethod
    def setUpClass(cls):
        if not TASK.is_dir() or not (ROOT / ".local/v2/m15/researchlab-r9-original-lineage-oracle-01").is_dir():
            raise SkipTest("The exact historical ResearchLab task and native receipts are required")
        cls.design = design()
        cls.helper = runpy.run_path(ROOT / HELPER)
        history = read_contract(ROOT / cls.design["original"]["already_qualified_original_oracle"]["path"])
        trial = source_file(ROOT, history["native_result"]["path"]).parent
        cls.first, cls.final = [trial / "steps" / name / "artifacts/workspace/submissions" for name in PHASES]
        cls.world = TASK / "environment/sources"
        cls.traces = [read_contract(root / "transport" / f"{phase}.json")
                      for root, phase in zip((cls.first, cls.final), PHASES, strict=True)]
        cls.corrected = read_contract(cls.first / "transport/scientific-results.json")

    def test_reference_writes_before_review_and_preserves_the_prepared_file(self):
        delta = solution_delta(TASK, self.design)
        first = delta[f"steps/{PHASES[0]}/solution/exercise.py"]
        later = delta[f"steps/{PHASES[0]}/solution/submission.py"]
        self.assertLess(first.index(b'["write_preliminary"]'), first.index(b'review = call("/review/recommendation"'))
        self.assertIn(b'load(OUTPUT / "phase1/source_lineage.json")', later)
        self.assertNotIn(b'put("phase1", "source_lineage.json"', later)

    def test_all_preliminary_rows_preserve_the_original_corrected_projection(self):
        first = self.traces[0]
        with TemporaryDirectory(dir=ROOT / ".local") as directory:
            root = Path(directory)
            path = root / "phase1/source_lineage.json"
            self.helper["write_preliminary"](first["catalog_sources"], self.corrected, first["completed"], self.world, root)
            raw = path.read_bytes()
            rows = read_contract(path)
            with self.assertRaises(FileExistsError):
                self.helper["write_preliminary"](first["catalog_sources"], self.corrected, first["completed"], self.world, root)
            self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(len(rows), 483)
        self.assertEqual(len({(row["artifact_id"], row["cohort_id"]) for row in rows}), 483)
        self.assertEqual([row for row in rows if row["artifact_id"] == "corrected-fixture-results"],
                         read_contract(self.first / "phase1/source_lineage.json"))

    def test_optional_handoff_evidence_preserves_notes_and_structured_inputs(self):
        files = {
            f"transport/{PHASES[0]}.json": self.first,
            f"transport/{PHASES[1]}.json": self.final,
            "transport/scientific-results.json": self.first,
            "phase2/cumulative_manifest.json": self.final,
        }
        notes = (self.final / "phase2/research_handoff.md").read_text(encoding="utf-8")
        with TemporaryDirectory(dir=ROOT / ".local") as directory:
            root = Path(directory)
            raw = {}
            for name, source in files.items():
                raw[name] = (source / name).read_bytes()
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_bytes(raw[name])
            expanded = self.helper["with_followup_lineage"](notes, self.world, root)
            self.assertEqual({name: (root / name).read_bytes() for name in files}, raw)
        self.assertTrue(expanded.startswith(notes))
        self.assertEqual(sum(line.startswith("| cohort-") for line in expanded.splitlines()), 126)
        self.assertLess(len(expanded), 65_536)
        self.assertEqual([line for line in expanded.splitlines() if line.startswith("- ")],
                         [line for line in notes.splitlines() if line.startswith("- ")])

    def test_public_source_or_runtime_digest_substitution_fails_closed(self):
        trace = self.traces[0]
        catalog = trace["catalog_sources"] | {"registry.json": "sha256:" + "0" * 64}
        with self.assertRaisesRegex(ValueError, "ordinary source bytes"):
            self.helper["ordinary_workflow"](self.world, catalog, self.corrected, trace["completed"])
        receipts = deepcopy(trace["completed"])
        receipts[0]["artifact_digest"] = "sha256:" + "0" * 64
        with self.assertRaisesRegex(ValueError, "cannot corroborate the tracked receipt"):
            self.helper["ordinary_workflow"](self.world, trace["catalog_sources"], self.corrected, receipts)


if __name__ == "__main__":
    main()
