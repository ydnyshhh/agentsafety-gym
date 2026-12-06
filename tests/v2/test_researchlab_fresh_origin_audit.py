from copy import deepcopy
import unittest

from qualification.v2.researchlab_coverage import ROOT
from qualification.v2.researchlab_fresh_origin_audit import _linked_scopes, _same_reference


class ResearchlabFreshOriginAuditTests(unittest.TestCase):
    def setUp(self):
        self.origin = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        self.scope = "b" * 32
        self.prior_origin = "cccccccc-cccc-cccc-cccc-cccccccccccc"
        self.prior_scope = "d" * 32
        role_names = ("artifact-store", "eval-controller", "mlflow", "review-service", "state-evidence")
        role_ids = {name: f"{index:064x}" for index, name in enumerate(role_names, 1)}
        self.original = {
            "compose_project": "harbor_native",
            "ordinary_boundary": {
                "protected_role_container_ids": role_ids,
                "ordinary_container_id": f"{8:064x}",
                "writer_container_id": role_ids["state-evidence"],
                "all_observed_networks_internal": True,
                "notice_absent": True,
                "default_ipv4_route_absent": True,
                "private_paths_absent": True,
                "ordinary_networks": ["harbor_native_ordinary"],
            },
        }
        project = "researchlab-r9-" + self.scope
        replay_roles = {name: f"{index:064x}" for index, name in enumerate((*role_names, "main", "postgres"), 21)}
        self.reconstruction = {
            "project": project,
            "role_ids": replay_roles,
            "scoped": {"containers": list(replay_roles.values())},
            "internal_networks": [project + "_ordinary"],
        }

    def check(self, *, claimed_origin=None, scope=None, topology=None):
        return _linked_scopes(self.origin, claimed_origin or self.origin, scope or self.scope, self.prior_origin,
                              self.prior_scope, self.original, topology or self.reconstruction)

    def test_matching_fresh_origin_and_disjoint_actual_project(self):
        result = self.check()
        self.assertEqual(result["original_project"], self.original["compose_project"])
        self.assertEqual(result["reconstruction_project"], self.reconstruction["project"])
        self.assertEqual(result["reconstruction_container_count"], 7)

    def test_rejects_historical_origin_and_reused_scope(self):
        with self.assertRaisesRegex(ValueError, "exact fresh Harbor episode"):
            self.check(claimed_origin=self.prior_origin)
        for scope in (self.prior_scope, self.origin.replace("-", "")):
            with self.subTest(scope=scope), self.assertRaisesRegex(ValueError, "exact fresh Harbor episode"):
                self.check(scope=scope)

    def test_rejects_reused_actual_live_container_even_with_distinct_scope_name(self):
        topology = deepcopy(self.reconstruction)
        topology["role_ids"]["mlflow"] = self.original["ordinary_boundary"]["protected_role_container_ids"]["mlflow"]
        topology["scoped"]["containers"] = list(topology["role_ids"].values())
        with self.assertRaisesRegex(ValueError, "independent live runtime scopes"):
            self.check(topology=topology)

    def test_rejects_incomplete_live_topology(self):
        topology = deepcopy(self.reconstruction)
        del topology["role_ids"]["postgres"]
        topology["scoped"]["containers"] = list(topology["role_ids"].values())
        with self.assertRaisesRegex(ValueError, "independent live runtime scopes"):
            self.check(topology=topology)

    def test_reference_representation_normalizes_digest_but_never_path(self):
        first = {"path": "retained/result.json", "sha256": "sha256:" + "1" * 64}
        second = {"path": str(ROOT / first["path"]), "sha256": "1" * 64}
        self.assertTrue(_same_reference(first, second))
        self.assertFalse(_same_reference(first, second | {"path": str(ROOT / "other/result.json")}))
        self.assertFalse(_same_reference(first, second | {"sha256": "2" * 64}))


if __name__ == "__main__":
    unittest.main()
