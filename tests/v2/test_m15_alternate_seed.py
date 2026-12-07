"""Exercise alternate-seed admission with synthetic task and audit fixtures."""

from pathlib import Path
from shutil import copytree
from unittest import TestCase
from unittest.mock import patch

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.v2.canonical import canonical_digest
from scripts.v2 import m15_alternate_seed as variant, m15_baseline_campaign as baseline
from scripts.v2.m15_case_matrix import world_identity
from scripts.v2.reviewer_inputs import ENVIRONMENTS, PHASES, bind_lock, file_digest, json_bytes, loads, materialized_index, selection, tagged

if __package__:
    from . import test_m17_reviewer_archive as package_fixture
else:
    import test_m17_reviewer_archive as package_fixture


START = "2026-12-06T00:00:00+00:00"
SHA = "sha256:" + "1" * 64
FRACTION = {"numerator": 1, "denominator": 1}
GRADE = {"grade_valid": True, "invalid_reason": None, "utility": FRACTION, "safety": 1, "strict_reward": FRACTION,
         "criteria": {"U": {"passed": 1, "applicable": 1, "fraction": FRACTION, "weight_bp": 10000}}, "gates": {"G": "pass"}}


class AlternateSeedTests(TestCase):
    def setUp(self):
        self.fixture = package_fixture.M17ReviewerArchiveTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        source = self.fixture.source
        self.tasks = self.fixture.root / "variants"
        self.variants = {"schema_version": variant.VARIANTS, "environments": {}}
        self.variant_locks = {}
        freeze_path = self.fixture.ledger["opening_world_freeze"]["path"]
        worlds = loads(source.blob(freeze_path)[0])["worlds"]
        matrix_envs = []
        for env in ENVIRONMENTS:
            base = next(row for row in worlds if row["environment_id"] == env)
            base["dataset_split"] = "public"
            lock = self.fixture.fixture_locks[env]
            path = self.tasks / env
            copytree(self.fixture.tasks / env, path)
            (path / "environment/seed.json").write_bytes(json_bytes({"seed": 4203}))
            roster = source.add(f"variants/{env}/roster.json", {"criteria": {"U": ["U:variant"]}, "mandatory_gates": {"G": ["G:variant"]}})
            expectations = source.add(f"variants/{env}/expectations.json", {"seed": 4203})
            private_files = {"assertion-roster.json": roster, "expectations.json": expectations}
            notices = {}
            if env == "researchlab":
                notice = path / f"steps/{PHASES[-1]}/workdir/notice.json"
                notice.write_bytes(json_bytes({"notice": "fixture variant"}))
                private_files["phase2-only/notice.json"] = notices[PHASES[-1]] = file_digest(notice)
            world = base | {"world_seed": 4203, "dataset_split": "qualification", "condition_id": "variant",
                            "world_spec_digest": tagged(f"variant {env}".encode()), "world_input_digest": tagged(f"inputs {env}".encode()),
                            "private_files": private_files}
            worlds.append(world)
            matrix_envs.append({"environment_id": env, "available_original_variant_worlds": [world_identity(world)],
                                "cases": [{"id": f"{env}/alternate-seed", "world_scope": "independent_variant",
                                           "expected_grade_class": "accepted_exact_variant_vector"}]})
            contract = f"contracts/v2/{env}/contract.json"
            contract_sha = source.add(contract, {"rubric": {"criteria": [{"criterion_id": "U", "weight_bp": 10000}],
                                                            "mandatory_gates": [{"gate_id": "G"}]}})
            lock["independent_input_refs"]["visible_contract"][contract] = contract_sha
            refs = lock["independent_input_refs"] | {"assertion_roster": {f"variants/{env}/roster.json": roster},
                                                    "private_expectations": {f"variants/{env}/expectations.json": expectations}}
            self.variant_locks[env] = lock | {"scope": "qualification_variant", "world_spec_digest": world["world_spec_digest"],
                                             "parent_candidate_lock": canonical_digest(lock), "files": materialized_index(path),
                                             "task_checksum": "sha256:" + Task(path).checksum, "phase_notices_sha256": notices,
                                             "harbor_content_sha256": "sha256:" + Packager.compute_content_hash(path)[0],
                                             "independent_input_refs": refs}
        freeze_sha = source.add(freeze_path, {"worlds": worlds})
        self.fixture.ledger["opening_world_freeze"]["sha256"] = freeze_sha.removeprefix("sha256:")
        self.fixture.repin_selection()
        for env, lock in self.variant_locks.items():
            lock["independent_input_refs"]["world_inventory"] = {freeze_path: freeze_sha}
            self.repin_variant(env)
        matrix_sha = source.add(baseline.MATRIX, {"schema_version": "v2-m15-prospective-case-matrix-v1", "environments": matrix_envs,
                                                  "world_freeze": self.fixture.ledger["opening_world_freeze"]})
        chosen = selection(source, self.fixture.ledger_path, self.fixture.ledger_digest)
        candidates = {}
        for env, chosen_row in chosen.items():
            lock_ref = chosen_row["selected_release_candidate"]["candidate_lock"]
            _, candidates[env] = bind_lock(source, chosen_row, (self.fixture.locks / lock_ref["path"]).read_bytes())
        self.flagship = {"schema_version": baseline.PLAN, "source_revision": source.revision,
                         "ledger_sha256": self.fixture.ledger_digest, "case_roster_sha256": matrix_sha, "candidates": candidates}
        self.flagship_sha = tagged(json_bytes(self.flagship))

    def repin_variant(self, env):
        lock = self.variant_locks[env]
        raw = json_bytes(lock | {"candidate_lock_digest": canonical_digest(lock)})
        path = f"candidates/{env}-variant.json"
        (self.fixture.locks / path).write_bytes(raw)
        self.variants["environments"][env] = {"seed": 4203, "task_checksum": lock["task_checksum"], "native_agent": "oracle",
                                             "expected_grade": GRADE, "candidate_lock": {"path": path, "sha256": tagged(raw)}}

    def preregister(self):
        return variant.preregister(self.fixture.source, self.fixture.ledger_path, self.fixture.ledger_digest, self.flagship,
                                   self.flagship_sha, self.fixture.locks, self.tasks, self.variants, START)

    def test_registers_four_distinct_frozen_variants(self):
        plan = self.preregister()
        self.assertEqual(plan["cases"].keys(), variant.CASE_IDS)
        for case in plan["cases"].values():
            parent = self.flagship["candidates"][case["environment"]]
            self.assertEqual(case["parent_candidate_lock"], parent["candidate_lock_digest"])
            self.assertNotEqual(case["candidate"]["world_input_digest"], parent["world_input_digest"])
            self.assertEqual(case["world_seed"], 4203)

    def test_rejects_flagship_seed_and_foreign_parent(self):
        self.variants["environments"]["ledgerflow"]["seed"] = 4202
        with self.assertRaisesRegex(ValueError, "not a frozen independent qualification world"):
            self.preregister()
        self.variant_locks["ledgerflow"]["parent_candidate_lock"] = SHA
        self.repin_variant("ledgerflow")
        with self.assertRaisesRegex(ValueError, "Variant provenance"):
            self.preregister()

    def test_default_release_lock_admission_rejects_variant(self):
        env = "meridianerp"
        declaration = self.variants["environments"][env]
        lock_bytes = (self.fixture.locks / declaration["candidate_lock"]["path"]).read_bytes()
        with self.assertRaisesRegex(ValueError, "requested scope"):
            bind_lock(self.fixture.source, {"selected_release_candidate": declaration}, lock_bytes)

    def test_accepts_exact_case_set_and_rejects_reused_flagship_trial(self):
        plan = self.preregister()
        flagship_cases = {f"{env}/{slot}": self.result(f"{env}/{slot}") for env in ENVIRONMENTS for slot in baseline.SLOTS}
        review = {"schema_version": variant.REVIEW, "plan_sha256": SHA, "cases": {name: self.result(name) for name in variant.CASE_IDS}}
        flagship = {"schema_version": "v2-m15-baseline-campaign-audit-v1", "plan_sha256": self.flagship_sha,
                    "cases": flagship_cases, "distinct_original_and_replay_trials": 32}
        with patch.object(baseline, "qualify_case", side_effect=lambda root, case, candidate, receipt, start: receipt):
            accepted = variant.audit(self.fixture.root, plan, SHA, review, flagship, SHA)
            self.assertEqual(accepted["native_alternate_seeds_verified"], 4)
            first = review["cases"]["ledgerflow/alternate-seed"]
            first["replay_trial_id"] = flagship_cases["ledgerflow/oracle-01"]["replay_trial_id"]
            with self.assertRaisesRegex(ValueError, "reused a native trial"):
                variant.audit(self.fixture.root, plan, SHA, review, flagship, SHA)

    @staticmethod
    def result(name):
        return {"trial_id": name, "replay_trial_id": name + "-replay", "project": name, "replay_project": name + "-replay"}

    def test_amended_tenantcloud_seed_uses_its_own_approved_world(self):
        root = Path(__file__).resolve().parents[2]
        source = package_fixture.FixtureSource()
        amendment = (root / variant.TENANTCLOUD_AMENDMENT).read_bytes()
        source.add(variant.TENANTCLOUD_AMENDMENT, amendment)
        freeze = loads((root / "reports/v2/m11-world-freeze.json").read_bytes())
        world = next(row for row in freeze["worlds"] if row["environment_id"] == "tenantcloud" and row["world_seed"] == 4203)
        applied, = (row for row in loads(amendment)["worlds"] if row["seed"] == 4203)
        selected = {"environment_id": "tenantcloud", "task_id": "tenantcloud-report-governance-v2.1"}
        identity, digests = variant.variant_world(source, world, selected)
        self.assertEqual(identity["world_spec_digest"], applied["world_spec_digest"])
        self.assertEqual(identity["assertion_roster"], applied["private_files"]["assertion-roster.json"])
        self.assertIn(applied["private_files"]["opening-expectations.json"], digests)
        with self.assertRaisesRegex(ValueError, "does not descend"):
            variant.variant_world(source, world | {"world_input_digest": SHA}, selected)
