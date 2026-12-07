"""Exercise the local-only handoff with actual fixture archives and audit doubles."""

from copy import deepcopy
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

if __package__:
    from . import test_m17_reviewer_archive as package_fixture
else:
    import test_m17_reviewer_archive as package_fixture

from scripts.v2 import m17_archive_native as native
from scripts.v2 import m17_handoff as handoff
from scripts.v2.reviewer_inputs import ARCHIVE, MANIFEST, json_bytes, loads, tagged


class LocalHandoffTests(TestCase):
    def setUp(self):
        fixture = package_fixture.M17ReviewerArchiveTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.root, self.source = fixture.root, fixture.source
        self.source.repository = self.root / "checkout"
        self.first, self.second = (fixture.build(name)[0] for name in ("first", "second"))
        manifest = loads((self.first / MANIFEST).read_bytes())
        self.static = handoff.verify(self.source, fixture.ledger_path, fixture.ledger_digest, self.first)
        self.evidence = {
            "selection_ledger": {"path": fixture.ledger_path.name, "sha256": fixture.ledger_digest},
            "static_audit": self.write("static.json", self.static),
        }
        self.m15 = {"schema_version": native.PLAN, "source_revision": self.source.revision,
                    "ledger_sha256": fixture.ledger_digest,
                    "candidates": {row["environment_id"]: row for row in manifest["tasks"]},
                    "cases": {f"{env}/{slot}": {"environment": env, "native_agent": agent, "expected_grade": {}}
                              for env in native.ENVIRONMENTS for slot, agent in native.SLOTS.items()}}
        self.evidence["m15_plan"] = self.write("m15-plan.json", self.m15)
        self.campaign = {"schema_version": native.M15_AUDIT, "plan_sha256": self.evidence["m15_plan"]["sha256"],
                         "native_oracles_verified": 12, "native_nops_verified": 4, "distinct_original_and_replay_trials": 32,
                         "cases": {name: {"trial_id": name + "original", "replay_trial_id": name + "replay",
                                          "project": name + "env", "replay_project": name + "replay-env"}
                                   for name in self.m15["cases"]}}
        self.evidence["m15_audit"] = self.write("m15-audit.json", self.campaign)
        self.native = native.prepare(self.source, fixture.ledger_path, fixture.ledger_digest, self.first, self.second,
                                     self.m15, self.evidence["m15_plan"]["sha256"], self.campaign,
                                     self.evidence["m15_audit"]["sha256"], self.root / "isolated-runs")
        self.evidence["archive_native_plan"] = self.write("native-plan.json", self.native)
        self.archive_audit = {"schema_version": "v2-m17-archive-native-audit-v1", "archive_sha256": self.native["archive_sha256"],
                              "native_archive_only_oracles_verified": 4, "native_archive_only_nops_verified": 4}
        self.evidence["archive_native_audit"] = self.write("native-audit.json", self.archive_audit)
        self.evidence.update({key: self.write(key + ".json", {"fixture": key})
                              for key in ("m15_observations", "archive_native_observations")})

        frozen = (Path(handoff.__file__).resolve().parents[2] / handoff.REGISTRY_PATH).read_bytes()
        self.source.add(handoff.REGISTRY_PATH, frozen)
        self.ledger = deepcopy(fixture.ledger)
        self.ledger["registry"] = {"path": handoff.REGISTRY_PATH, "sha256": handoff.REGISTRY_SHA256}
        self.ledger["claims"] = {"publication_authorized": False, "publication_completed": False}
        self.ledger["gates"] = {
            row["id"]: {"status": "passed", "scoped_evidence_candidate_id": None, "observed_outcome": "fixture",
                        "expected_outcome": row["pass_condition"], "evidence": [self.mandatory("static_audit")]}
            for row in loads(frozen)["gates"]
        }
        self.ledger["gates"]["V2-A32"]["evidence"].append(self.mandatory("archive_native_audit"))
        self.ledger["gates"]["V2-A36"] = {"status": "in_progress"}

    def write(self, name, document):
        data = json_bytes(document)
        (self.root / name).write_bytes(data)
        return {"path": name, "sha256": tagged(data)}

    def mandatory(self, key):
        ref = self.evidence[key]
        return {"path": ref["path"], "sha256": ref["sha256"].removeprefix("sha256:"), "scope": "mandatory acceptance evidence"}

    def check(self, archive_audit=None, campaign=None):
        evidence = self.evidence | {"qualification_ledger": self.write("qualified.json", self.ledger)}
        inputs = {"schema_version": handoff.INPUTS, "evidence": evidence}
        with patch.object(handoff.baseline, "audit", return_value=campaign or self.campaign), \
                patch.object(handoff.native, "audit", return_value=archive_audit or self.archive_audit):
            return handoff.check(self.source, self.root, self.first, self.second, inputs, tagged(json_bytes(inputs)))

    def test_local_handoff_binds_artifacts_without_an_existing_a36_pass(self):
        verified = self.check()
        self.assertEqual(verified["status"], "local-handoff-verified")
        self.assertEqual(verified["package_files_sha256"][ARCHIVE], self.static["archive_sha256"])
        self.assertEqual(verified["prerequisites_verified"], handoff.GATE_IDS[:-1])
        self.assertEqual(verified["publication"], {"authorized": False, "completed": False})

    def test_handoff_rejects_open_prerequisite_and_external_publication_claim(self):
        gate = self.ledger["gates"]["V2-A09"]
        gate["status"] = "in_progress"
        with self.assertRaisesRegex(ValueError, "lacks full-scope qualification for V2-A09"):
            self.check()
        gate["status"] = "passed"
        self.ledger["claims"]["publication_completed"] = True
        with self.assertRaisesRegex(ValueError, "unpublished status"):
            self.check()

    def test_handoff_rejects_missing_delivery_audit_binding(self):
        self.ledger["gates"]["V2-A32"]["evidence"].pop()
        with self.assertRaisesRegex(ValueError, "must link these exact static and archive-native audits"):
            self.check()

    def test_handoff_rejects_changed_run_plan_and_unreproducible_native_audit(self):
        changed = deepcopy(self.native)
        changed["cases"]["ledgerflow/oracle"]["inventory_sha256"] = tagged(b"different inventory")
        self.evidence["archive_native_plan"] = self.write("altered-plan.json", changed)
        with self.assertRaisesRegex(ValueError, "extracted input population changed"):
            self.check()
        self.evidence["archive_native_plan"] = self.write("native-plan.json", self.native)
        with self.assertRaisesRegex(ValueError, "archive-only native audit could not be reproduced"):
            self.check(archive_audit=self.archive_audit | {"native_archive_only_nops_verified": 3})

    def test_cli_refuses_to_write_a_sidecar_into_the_exact_package(self):
        args = ["m17_handoff", "--repository", str(self.root), "--evidence-root", str(self.root),
                "--package", str(self.first), "--repeat-package", str(self.second), "--inputs", "inputs.json",
                "--output", str(self.first / "handoff.json"), "--source-commit", self.source.revision,
                "--inputs-sha256", tagged(b"example")]
        with patch("sys.argv", args), self.assertRaisesRegex(ValueError, "outside both package directories"):
            handoff.main()
        self.assertFalse((self.first / "handoff.json").exists())
