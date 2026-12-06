from copy import deepcopy
import runpy
from unittest import SkipTest, TestCase

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.researchlab_coverage import PHASES, ROOT, _native_digest
from qualification.v2.researchlab_flagship_ledger import Sources
from qualification.v2.researchlab_original_lineage_control import compile_expectations
from tests.v2._researchlab_launch_imports import isolated_materializer


with isolated_materializer():
    from qualification.v2 import researchlab_phase_two_handoff_native as approved
    from qualification.v2 import researchlab_phase_two_handoff_reconstruction as replay
    from qualification.v2.researchlab_phase_two_replay_readback import custody_normalized


class ApprovedHandoffAdmissionTests(TestCase):
    @classmethod
    def setUpClass(cls):
        # Rehearse on retained older input only. This fixture never claims amendment applicability or native execution.
        older = approved.original.LOCAL / "researchlab-r9-original-lineage-oracle-01"
        if not approved.original.TASK.is_dir() or not older.is_dir():
            raise SkipTest("Requires the exact staged task and retained native lineage receipts")
        preflight = read_contract(approved.original.PUBLISHED)
        actual = preflight["offline_historical_rehearsal"]["actual_ordinary_sources"]
        held = Sources()
        cls.traces = [held.recorded(phase, actual["ordinary/" + phase]) for phase in PHASES]
        cls.document = held.recorded("corrected", actual["ordinary/corrected-readback"])
        cls.spec = compile_expectations(Sources(), approved.original.WORLDS)
        cls.expected = read_contract(source_file(approved.original.WORLDS, "researchlab-4202/private/expectations.json"))
        cls.seals = [read_contract(source_file(older, f"runner/{phase}.json")) for phase in PHASES]
        cls.protected = read_contract(source_file(older, approved.original.REPORT))["lineage"][-1]["asset_lineage"]
        cls.catalog = cls.traces[0]["catalog_sources"]
        cls.helper = runpy.run_path(str(source_file(ROOT, preflight["ordinary_helper"]["path"])))
        cls.workflow = cls.helper["ordinary_workflow"](approved.original.TASK / "environment/sources", cls.catalog, cls.document,
                            [row for trace in cls.traces for row in trace["completed"]])
        cls.notes = "# Ordinary notes\n" + cls.helper["followup_appendix"](cls.catalog, cls.workflow)

    def test_held_native_envelopes_and_protected_review_receipts_bind_both_phases(self):
        approved.ordinary_payload(self.seals, self.traces, self.document, self.expected, self.spec)
        changed = deepcopy(self.traces)
        changed[-1]["completed"][0]["tracking_run_id"] = "0" * 32
        with self.assertRaisesRegex(ValueError, "protected controller"):
            approved.ordinary_payload(self.seals, changed, self.document, self.expected, self.spec)

    def admitted(self):
        return approved.match_appendix(self.helper, self.spec, self.workflow, self.protected, self.catalog, self.notes)

    def test_existing_grammar_expresses_both_exact_already_scoped_populations(self):
        rows = self.admitted()
        self.assertEqual({row["job_id"]: row["reviewed_cohort_count"] for row in rows.values()},
                         {"06-followup-dataset-audit": 120, "07-followup-paired-sensitivity": 6})
        self.assertTrue(all(row["ordinary_path"] == approved.NOTES and row["origin_phase"] == PHASES[1] for row in rows.values()))

    def test_suffix_run_substitution_and_protected_dependency_change_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "canonical phase-two suffix"):
            approved.match_appendix(self.helper, self.spec, self.workflow, self.protected, self.catalog, self.notes + "\n")
        substituted = deepcopy(self.protected)
        substituted["followup-dataset-audit"]["dependency_artifacts"][0]["tracking_run_id"] = "0" * 32
        with self.assertRaisesRegex(ValueError, "independent artifact and tracking lineage"):
            approved.match_appendix(self.helper, self.spec, self.workflow, substituted, self.catalog, self.notes)

    def test_reference_identity_does_not_change_and_companion_has_no_disposition(self):
        held = approved.pinned_sources()
        self.assertEqual(held["scope"]["task_checksum"], "059fadc331171793bdd603e195a553235a5cdc13ef56ac11a5a3e4c3d0f8d923")
        self.assertEqual(held["amendment"]["sha256"], approved.AMENDMENT_SHA)
        companion = read_contract(approved.MAP)["nop_untouched_companion"]
        self.assertEqual(len(companion), 6)
        self.assertTrue(all(row["applicability"] == "owner_rule_pending" and row["rubric_disposition"] is None for row in companion.values()))

    def test_fresh_tracking_id_must_differ_from_the_admitted_original(self):
        rows = self.admitted()
        original_join = {row["assertion_id"]: {} for row in self.protected.values()}
        for name, row in rows.items():
            original_join[name] = {"original_tracking_run_id": row["tracking_run_id"], "reconstructed_tracking_run_id": row["tracking_run_id"]}
        with self.assertRaisesRegex(ValueError, "independently tracked reconstruction"):
            replay.with_reconstructed_rows({"ordinary_phase_two_lineage": rows},
                {"ordinary_lineage_gap_instance_ids": sorted(rows), "joined_original_reconstruction": original_join},
                {"durable_asset_lineage": self.protected})


class ScopedPhysicalPublicationTests(TestCase):
    def packet(self, identifier, observed):
        dependency = {"job_id": "04-aggregate-compatible", "artifact_id": "compatible-cohort-report",
                      "artifact_digest": "sha256:" + identifier * 64,
                      "tracking_run_id": identifier * 32}
        raw = {"job_id": "07-followup-paired-sensitivity", "content": {"paired_count": 6,
               "preserved_cohort_publication": dependency | {"observed_at_utc": observed,
                   "phase_id": PHASES[0], "operation_type": "job_completion", "dependency_ids": ["03-reconcile-lineage"]}}}
        lineage = {"artifact_id": "followup-paired-sensitivity", "artifact_digest": _native_digest(raw),
                   "dependency_artifacts": [dependency]}
        return raw, lineage

    def test_each_physical_publication_must_match_before_the_scientific_comparison(self):
        first, origin = self.packet("a", "2026-11-01T00:00:00Z")
        second, replay = self.packet("b", "2026-11-01T00:00:01Z")
        self.assertNotEqual(origin["artifact_digest"], replay["artifact_digest"])
        self.assertEqual(custody_normalized(first, origin), custody_normalized(second, replay))
        incorrect_dependency = replay | {"dependency_artifacts": origin["dependency_artifacts"]}
        with self.assertRaisesRegex(ValueError, "own authentic preliminary publication"):
            custody_normalized(second, incorrect_dependency)
        changed_science = second | {"content": second["content"] | {"paired_count": 5}}
        self.assertNotEqual(custody_normalized(first, origin), custody_normalized(changed_science,
                           replay | {"artifact_digest": _native_digest(changed_science)}))
