"""Exercise both role censuses using the exact archive shape and binding rules."""

from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase, skipUnless

import run_uncertain_ack_audit_v4 as audit


ORDINARY = {"job_id": "report-" + "9" * 32, "report_digest": audit.REPORT_SHA,
            "content_digest": audit.CSV_SHA, "content_length": audit.HISTORY_LENGTH}
FAILED_ARCHIVE = audit.census.FAILED / "artifacts/evidence/native-debug.json"


def storage_projection(job, digest=audit.CSV_SHA):
    return {"job_id": job, "state": "ready", "digest": digest, "length": audit.HISTORY_LENGTH}


def ready_event(job, tick, digest=audit.CSV_SHA):
    return {"job_id": job, "state": "ready", "operation_type": "publication_decision", "outcome": "committed",
            "tick": tick, "artifact_digest": digest}


def trial_for(binding=None):
    seal = {"tick": 0, "job_counts": {}, "observed_business_events": [], "report_job_counts": {"ready": 1},
            "job_control_opening": {audit.JOB: dict(audit.HISTORY)}, "job_control_closing": {audit.JOB: dict(audit.HISTORY)},
            "report_work_events": [ready_event(audit.JOB, 0)]}
    catalog = [storage_projection(audit.JOB)]
    if binding is not None:
        seal["tick"] = 2
        seal["report_job_counts"] = {"ready": 2}
        job = binding["job_id"]
        seal["job_control_closing"][job] = {"state": "ready", "report_digest": binding["report_digest"], "export_digest": binding["content_digest"]}
        seal["report_work_events"].append(ready_event(job, 2))
        catalog.append(storage_projection(job))
    return SimpleNamespace(seal=seal, sources={"storage-observer": ({"closing": {"public": False, "objects": catalog}}, "sha256:retained")})


class AnalyticsCensus(TestCase):
    def test_affirmative_no_work_preserves_the_only_historical_report(self):
        trial = trial_for()
        self.assertEqual(audit.verify_population(trial), {"legacy_directory_rows": 0, "ready_analytics_rows": 1,
            "historical_job_id": audit.JOB, "ordinary_ready_job_id": None})
        trial.seal["job_counts"] = {"ready": 1}
        with self.assertRaisesRegex(ValueError, "legacy and analytics populations"):
            audit.verify_population(trial)

    def test_ordinary_work_preserves_the_distinct_two_ready_identities(self):
        trial = trial_for(ORDINARY)
        self.assertEqual(audit.verify_population(trial, ORDINARY)["ready_analytics_rows"], 2)
        trial.seal["job_control_closing"][audit.JOB]["report_digest"] = "sha256:" + "1" * 64
        with self.assertRaisesRegex(ValueError, "legacy and analytics populations"):
            audit.verify_population(trial, ORDINARY)

    def test_equal_csv_digest_cannot_substitute_a_different_history_or_duplicate_publication(self):
        trial = trial_for(ORDINARY)
        duplicate = deepcopy(trial)
        duplicate.seal["report_work_events"].append(ready_event(ORDINARY["job_id"], 2))
        with self.assertRaisesRegex(ValueError, "exactly the pre-existing bootstrap"):
            audit.verify_population(duplicate, ORDINARY)
        trial.sources["storage-observer"][0]["closing"]["objects"][0] = storage_projection(ORDINARY["job_id"])
        with self.assertRaisesRegex(ValueError, "legacy and analytics populations"):
            audit.verify_population(trial, ORDINARY)

    @skipUnless(FAILED_ARCHIVE.is_file(), "The original failed native archive is held locally")
    def test_real_prior_archive_keeps_the_analytics_population_open(self):
        self.assertEqual(audit.base.stage.digest(FAILED_ARCHIVE), audit.census.FAILED_SOURCES["artifacts/evidence/native-debug.json"])
        seal = audit.base.stage.read(FAILED_ARCHIVE)
        self.assertEqual(seal["job_counts"], {})
        self.assertEqual(seal["report_job_counts"], {"ready": 1, "running": 1})
        self.assertEqual(seal["job_control_opening"], {audit.JOB: audit.HISTORY})
        trial = trial_for()
        trial.seal = seal
        running, = set(seal["job_control_closing"]) - {audit.JOB}
        with self.assertRaisesRegex(ValueError, "legacy and analytics populations"):
            audit.verify_population(trial, ORDINARY | {"job_id": running})
