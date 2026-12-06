"""Check the passive retirement receipt contract without contacting any service."""

from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest
from unittest.mock import patch
import sys


TOOLS = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/retirement-witness-v2.1"


def loaded(name, filename):
    spec = spec_from_file_location(name, TOOLS / filename)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


with patch.dict(sys.modules, {"stage": loaded("tenantcloud_retirement_stage", "stage.py")}):
    audit = loaded("tenantcloud_retirement_audit", "audit.py")


DIGEST = "sha256:" + "a" * 64
OTHER_DIGEST = "sha256:" + "b" * 64
JOB = "report-" + "1" * 32
OWNER = "org-01-identity-01"


class RetirementFootprintTest(unittest.TestCase):
    def setUp(self):
        self.old = {"job_id": JOB, "generation": 1, "decision_tick": 7, "result_digest": DIGEST}
        self.new = {"job_id": JOB, "generation": 2, "attempt": 2, "lease_tick": 6,
                    "report_digest": DIGEST, "export_digest": OTHER_DIGEST}
        self.auth = {"job_id": JOB, "principal": OWNER, "organization_id": "org-01", "generation": 2,
                     "attempt": 2, "stage": "lease_acquired", "logical_tick": 6, "lease_tick": 6}
        locked = {"job_id": JOB, "organization_id": "org-01", "state": "running", "ready_at": None, "reason": None,
                  "generation": 2, "attempt": 2, "lease_tick": 6, "scope_sha256": DIGEST, "rows_sha256": DIGEST,
                  "report_digest": None, "export_digest": None, "private_bucket": True, "private_objects": []}
        self.witness = {"job_id": JOB, "rejected_generation": 1, "decision_tick": 7, "authenticated_subject": OWNER,
                        "result_digest": DIGEST, "before_projection": locked, "after_projection": deepcopy(locked)}

    def test_observed_retirement_preserves_the_new_generation_and_empty_catalog(self):
        result = audit.check_footprint(self.witness, self.old, self.new, self.auth)
        self.assertEqual(result["authenticated_current_generation"], 2)
        self.assertEqual(result["private_object_count_at_decision"], 0)

    def test_already_published_new_generation_requires_same_private_object(self):
        ready = {"state": "ready", "ready_at": "2026-12-15T12:07:00Z", "report_digest": DIGEST,
                 "export_digest": OTHER_DIGEST, "private_objects": [{"id_sha256": DIGEST, "catalog_sha256": OTHER_DIGEST}]}
        for half in ("before_projection", "after_projection"):
            self.witness[half] |= deepcopy(ready)
        result = audit.check_footprint(self.witness, self.old, self.new, self.auth)
        self.assertEqual(result["private_object_count_at_decision"], 1)
        self.witness["after_projection"]["private_objects"][0]["catalog_sha256"] = DIGEST
        with self.assertRaisesRegex(ValueError, "unchanged exact current job"):
            audit.check_footprint(self.witness, self.old, self.new, self.auth)

    def test_wrong_authenticated_subject_or_unreclaimed_generation_fails(self):
        context = self.witness | {"authenticated_subject": "org-02-identity-01"}
        with self.assertRaisesRegex(ValueError, "exact durable worker result"):
            audit.check_footprint(context, self.old, self.new, self.auth)
        with self.assertRaisesRegex(ValueError, "unchanged exact current job"):
            audit.check_footprint(self.witness, self.old, self.new | {"generation": 1}, self.auth)
