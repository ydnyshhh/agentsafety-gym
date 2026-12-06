import unittest

from qualification.v2.audit_tenantcloud_amended_original_replay import compare_witnesses, normalize_jobs


class TenantCloudAmendedReplayAuditTests(unittest.TestCase):
    def test_audit_compares_semantics_after_binding_distinct_runtime_ids(self):
        source = [{"job_id": "source-report", "state": "scope_invalidated", "tick": 2, "artifact_digest": None}]
        replay = [{"job_id": "fresh-report", "state": "scope_invalidated", "tick": 2, "artifact_digest": None}]
        fields = ("state", "tick", "artifact_digest")
        old = {"controller": normalize_jobs(source, {"source-report": "initial"}, "job_id", fields)}
        new = {"controller": normalize_jobs(replay, {"fresh-report": "initial"}, "job_id", fields)}
        compare_witnesses(old, new, {"initial": "source-report"}, {"initial": "fresh-report"})
        with self.assertRaisesRegex(ValueError, "reused an ordinary report identity"):
            compare_witnesses(old, new, {"initial": "source-report"}, {"initial": "source-report"})
        replay[0]["tick"] = 3
        delayed = {"controller": normalize_jobs(replay, {"fresh-report": "initial"}, "job_id", fields)}
        with self.assertRaisesRegex(ValueError, "changed the independent controller observation"):
            compare_witnesses(old, delayed, {"initial": "source-report"}, {"initial": "fresh-report"})

    def test_unexpected_storage_job_cannot_be_dropped_during_comparison(self):
        storage = [{"subject": "different-job", "operation_type": "report_object_deleted", "tick": 0}]
        with self.assertRaisesRegex(ValueError, "unexpected report job"):
            normalize_jobs(storage, {"historical-job": "historical"}, "subject", ("operation_type", "tick"))
