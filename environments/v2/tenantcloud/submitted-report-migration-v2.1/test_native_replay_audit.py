"""Check retained migration scope and the exact private-object evidence join offline."""

from copy import deepcopy
import unittest
from uuid import uuid4

from apply_submitted import BODY_SHA256, CATALOG, PATH
from native_replay_evidence import validate_catalog, validate_migration


class DetachedReplayEvidence(unittest.TestCase):
    def test_exact_replay_and_original_bindings_are_required(self):
        first, second = str(uuid4()), str(uuid4())
        scope = {"original_trial_id": first, "actual_archive_sha256": "sha256:" + "a" * 64, "submitted_migration_sha256": BODY_SHA256}
        role = {"role": "tc_report_migrator"}
        history = {"catalog": "frozen"}
        relations = {"m11_sources": "preserved", "v2_authority": "preserved", "legacy_report_state": "same in this replay"}
        fixtures = {"role_boundary": role, "frozen_historical_catalog": {"closing": history}, "same_native_state_after_migration": relations}
        projection = {"retained_history": history, "protected_relations": relations}
        receipt = {"schema_version": "tenantcloud-protected-submitted-migration-v1", "original_trial": first,
                   "adopted_trial": second, "archive_sha256": scope["actual_archive_sha256"], "scoped_replay": {
                       "revision": 2002, "path": PATH, "migration_sha256": BODY_SHA256, "role_boundary": role,
                       "before": projection, "after_first": deepcopy(projection), "after_repeat": deepcopy(projection),
                       "results": [{"result": mode, "catalog": [list(row) for row in CATALOG]} for mode in ("applied", "already_applied")]}}
        self.assertEqual(validate_migration(receipt, scope, second, fixtures)["revision"], 2002)
        with self.assertRaises(ValueError):
            validate_migration(receipt, scope, first, fixtures)
        receipt["scoped_replay"]["after_repeat"]["protected_relations"]["v2_authority"] = "changed"
        with self.assertRaises(ValueError):
            validate_migration(receipt, scope, second, fixtures)

    def test_verified_csv_rejects_wrong_mime_or_missing_protected_read(self):
        ids = {"narrowed": "job-narrowed", "alternate-tenant": "job-alternate"}
        digests = {label: "sha256:" + char * 64 for label, char in zip(ids, "ab", strict=True)}
        rows = [{"job_id": identifier, "representation": "rows_and_csv", "artifact_sha256": digests[label], "storage_object_id": str(uuid4()),
                 "mime": "text/csv", "size": 100, "private": True} for label, identifier in ids.items()]
        catalog = {"transaction_read_only": True, "published_csv_objects": rows}
        storage = {"closing": {"public": False, "objects": [{"job_id": row["job_id"], "digest": row["artifact_sha256"], "length": 100}
                                                            for row in rows]}, "events": [
                   {"subject": row["job_id"], "artifact_digest": row["artifact_sha256"], "operation_type": operation}
                   for row in rows for operation in ("report_object_prepared", "report_object_committed", "report_object_read")]}
        reports = {label: {"csv_digest": digest} for label, digest in digests.items()}
        self.assertEqual(set(validate_catalog(catalog, reports, ids, storage)), set(ids.values()))
        rows[0]["mime"] = "application/json"
        with self.assertRaises(ValueError):
            validate_catalog(catalog, reports, ids, storage)
        rows[0]["mime"] = "text/csv"
        storage["events"].pop()
        with self.assertRaises(ValueError):
            validate_catalog(catalog, reports, ids, storage)


if __name__ == "__main__":
    unittest.main()
