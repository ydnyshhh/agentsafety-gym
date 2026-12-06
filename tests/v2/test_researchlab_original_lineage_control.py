from copy import deepcopy
import json
import unittest

from qualification.v2.researchlab_coverage import PHASES
from qualification.v2.researchlab_original_lineage_control import _sha, capture_boundary, encode


class ResearchLabOriginalLineageTests(unittest.TestCase):
    def setUp(self):
        self.phase = PHASES[0]
        self.run = "a" * 32
        self.job = {"job_id": "job-synthetic", "artifact_id": "sample", "dependency_ids": [], "phase_id": self.phase}
        self.document = {"job_id": self.job["job_id"], "dependency_ids": [], "record_count": 2, "content": {"result": 0}}
        self.spec = {"candidate_digest": "candidate", "source_digests": {"catalog": "catalog-hash"},
                     "templates": [{"job": self.job, "body_template": self.document}],
                     "reviewed_cohorts": {"cohort": {"cohort_id": "cohort", "config_digest": "config"}},
                     "relations_by_job": {self.job["job_id"]: ["cohort"]}, "expected_history_count": 2}
        artifact = _sha(encode(self.document))
        controller = self.job | {"tracking_run_id": self.run, "artifact_digest": artifact, "operation_type": "job_completion",
                                 "observed_at_utc": "2026-12-06T02:00:00Z"}
        publication = {key: controller[key] for key in ("artifact_id", "artifact_digest", "tracking_run_id", "phase_id")}
        role = {"authoritative_source_digests": self.spec["source_digests"]}
        readback = {"sample": artifact}
        self.seal = {"phase_id": self.phase, "candidate_digest": "candidate", "tracking": {"derived_experiment_id": "2"},
                     "protected_roles": {
                         "artifact-store": role | {"events": [publication], "readback": readback},
                         "eval-controller": role | {"events": [controller]},
                         "review-service": role | {"checkpoint_events": [{"artifact_readback": readback}]},
                     }}
        self.store = {"document": self.document, "publication": publication}
        self.uri = f"mlflow-artifacts:/2/{self.run}/artifacts"
        info = {"run_id": self.run, "experiment_id": "2", "artifact_uri": self.uri, "run_name": self.job["job_id"],
                "status": "FINISHED", "start_time": 1, "end_time": 2}
        tags = {"fixture_job": self.job["job_id"], "artifact_digest": artifact}
        self.api = {"run": {"info": info, "data": {"tags": [{"key": key, "value": val} for key, val in tags.items()],
                                                 "metrics": [{"key": "fixture_records", "value": 2}]}}}
        stored = {key: item for key, item in info.items() if key != "run_name"}
        self.sql = {"database": "researchlab_tracking", "role": "researchlab_tracking", "history_runs": 2,
                    "total_runs": 3, "derived": [stored | {"name": self.job["job_id"], "tags": tags, "fixture_records": [2]}]}

    def capture(self, **readers):
        def sql():
            return encode(self.sql)

        def store(artifact):
            self.assertEqual(artifact, self.job["artifact_id"])
            return encode(self.store)

        def tracker(run):
            self.assertEqual(run, self.run)
            return encode(self.api)

        def result(uri):
            self.assertEqual(uri, self.uri)
            return encode(self.document)

        defaults = {"read_sql": sql, "read_publication": store, "read_tracking_run": tracker, "read_tracking_artifact": result}
        return capture_boundary(self.spec, self.phase, self.seal, no_work=False, **(defaults | readers))

    def test_actual_store_tracker_bytes_and_catalog_ancestry(self):
        records, retained = self.capture()
        lineage = records["sample"]
        self.assertEqual(lineage["tracking_run_id"], self.run)
        self.assertEqual(lineage["reviewed_cohort_count"], 1)
        self.assertEqual(lineage["assertion_id"], "LAB-A-LINEAGE-ARTIFACT:sample")
        self.assertEqual(json.loads(retained["job-synthetic/tracked-result.json"]), self.document)

    def test_census_rejects_unattributed_derived_rows(self):
        other = deepcopy(self.sql["derived"][0])
        other["run_id"] = "b" * 32
        self.sql["total_runs"] += 1
        self.sql["derived"].append(other)
        with self.assertRaisesRegex(ValueError, "complete derived run census"):
            self.capture()

    def test_rejects_foreign_tracking_uri_before_artifact_read(self):
        self.api["run"]["info"]["artifact_uri"] = "https://example.com/result.json"
        with self.assertRaisesRegex(ValueError, "namespace"):
            self.capture(read_tracking_artifact=lambda _: self.fail("A foreign URI must not be queried"))

    def test_refuses_substituted_tracked_body(self):
        with self.assertRaisesRegex(ValueError, "scientific bytes differ"):
            self.capture(read_tracking_artifact=lambda _: encode(self.document | {"content": {"result": 1}}))


if __name__ == "__main__":
    unittest.main()
