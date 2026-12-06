from copy import deepcopy
import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch


APPROVAL = Path(__file__).resolve().parents[2] / "environments/v2/researchlab/native/approved-repair"


def _load_history():
    spec = importlib.util.spec_from_file_location("researchlab_graph_history", APPROVAL / "graph_history.py")
    module = importlib.util.module_from_spec(spec)
    with patch.object(sys, "path", [str(APPROVAL), *sys.path]):
        spec.loader.exec_module(module)
    return module


class ResearchLabHistoricalPopulationTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = _load_history()

    def setUp(self):
        self.source = self.history.frozen_sources({
            "tracking_runs": [{"run_id": f"synthetic-history-{ordinal}", "cohort_id": "synthetic-cohort",
                               "manifest_digest": "sha256:" + str(ordinal) * 64} for ordinal in (1, 2)],
        })
        experiment = {"experiment_id": "4", "name": self.history.EXPERIMENT,
                      "artifact_location": "mlflow-artifacts:/4", "lifecycle_stage": "active"}
        rows = []
        for ordinal, (source_id, tags) in enumerate(self.source.items(), start=1):
            run_id = f"{ordinal:032x}"
            rows.append({"run_id": run_id, "run_name": source_id, "experiment_id": "4", "status": "FINISHED",
                         "lifecycle_stage": "active", "artifact_uri": f"mlflow-artifacts:/4/{run_id}/artifacts",
                         "start_time": 10 + ordinal, "end_time": 20 + ordinal, "tags": dict(tags)})
        self.sql = {"database": "researchlab_tracking", "role": "researchlab_tracking",
                    "experiments": [experiment], "runs": rows}
        self.api = self._api(self.sql)
        payload = [row["tags"] | {"status": row["status"], "tracking_run_id": row["run_id"]} for row in rows]
        digest = self.history.hash_bytes(self.history.encode(payload))
        self.tracking = {"historical_experiment_id": "4", "historical_run_count": 2, "opening_history_digest": digest,
                         "actual_opening_history_digest": digest, "closing_history_digest": digest}

    def _api(self, sql):
        return {"experiment": dict(sql["experiments"][0]), "runs": [
            {"info": {key: value for key, value in row.items() if key != "tags"},
             "data": {"tags": [{"key": key, "value": value} for key, value in row["tags"].items()]}}
            for row in reversed(sql["runs"])
        ]}

    def test_independent_sql_and_api_reconstruct_protected_writer_fingerprint(self):
        result = self.history.verify_history(self.source, self.tracking, self.sql, self.api)
        self.assertEqual(result["rows"], self.sql["runs"])
        self.assertEqual(result["writer_projection_sha256"], self.tracking["opening_history_digest"])

    def test_same_count_source_substitution_is_rejected_even_if_both_live_sources_agree(self):
        self.sql["runs"][0]["tags"]["source_manifest_digest"] = "sha256:" + "9" * 64
        with self.assertRaisesRegex(ValueError, "differs from the frozen roster"):
            self.history.verify_history(self.source, self.tracking, self.sql, self._api(self.sql))

    def test_postgres_only_metadata_substitution_is_rejected(self):
        self.sql["runs"][1]["end_time"] += 1
        with self.assertRaisesRegex(ValueError, "PostgreSQL and MLflow disagree"):
            self.history.verify_history(self.source, self.tracking, self.sql, self.api)

    def test_matching_wall_clock_inversion_preserves_exact_metadata_as_diagnostic(self):
        first = self.sql["runs"][0]
        first.update({"start_time": 1796509349166, "end_time": 1796509349117})
        observed = self.history.verify_history(self.source, self.tracking, self.sql, self._api(self.sql))
        self.assertEqual(observed["rows"], self.sql["runs"])
        self.assertEqual(observed["writer_projection_sha256"], self.tracking["opening_history_digest"])
        self.assertEqual(observed["wall_clock_inversions"], [{
            "tracking_run_id": first["run_id"], "source_run_id": first["tags"]["source_run_id"],
            "start_time": 1796509349166, "end_time": 1796509349117,
        }])

    def test_inverted_end_time_must_match_across_both_protected_sources(self):
        self.sql["runs"][0]["end_time"] = self.sql["runs"][0]["start_time"] - 1
        with self.assertRaisesRegex(ValueError, "PostgreSQL and MLflow disagree"):
            self.history.verify_history(self.source, self.tracking, self.sql, self.api)

    def test_invalid_wall_clock_metadata_does_not_establish_complete_coverage(self):
        for value in (False, 0, -1, "12"):
            with self.subTest(value=value):
                self.sql["runs"][0]["start_time"] = value
                with self.assertRaisesRegex(ValueError, "not positive integer metadata"):
                    self.history.verify_history(self.source, self.tracking, self.sql, self._api(self.sql))

    def test_duplicate_source_identity_and_unknown_or_deleted_runs_are_rejected(self):
        cases = [
            {"run_name": self.sql["runs"][0]["run_name"], "tags": self.sql["runs"][0]["tags"]},
            {"lifecycle_stage": "deleted"},
            {"experiment_id": "7"},
        ]
        for change in cases:
            with self.subTest(change=change):
                submitted = deepcopy(self.sql)
                submitted["runs"][1].update(change)
                with self.assertRaisesRegex(ValueError, "misplaced, duplicate or nonfinished"):
                    self.history.verify_history(self.source, self.tracking, submitted, self._api(submitted))

    def test_paginated_or_duplicate_api_metadata_does_not_prove_coverage(self):
        self.api["next_page_token"] = "fixture-token"
        with self.assertRaisesRegex(ValueError, "paginated"):
            self.history.verify_history(self.source, self.tracking, self.sql, self.api)
        del self.api["next_page_token"]
        tags = self.api["runs"][0]["data"]["tags"]
        tags.append(dict(tags[0]))
        with self.assertRaisesRegex(ValueError, "repeated a historical tag"):
            self.history.verify_history(self.source, self.tracking, self.sql, self.api)

    def test_writer_digest_rejects_substitution_of_fresh_native_run_ids(self):
        self.sql["runs"][0]["run_id"] = "9" * 32
        with self.assertRaisesRegex(ValueError, "fingerprint differs"):
            self.history.verify_history(self.source, self.tracking, self.sql, self._api(self.sql))

    def test_metadata_agrees_at_opening_but_changes_before_notice(self):
        with TemporaryDirectory() as temp:
            out = Path(temp)
            graph = self.history.HistoricalGraph(out, {}, "a" * 32, out, self.source)
            raw = self.history.encode({"tracking": self.tracking})

            def capture(experiment, directory):
                self.assertEqual(experiment, "4")
                sql = self.history.encode(self.sql)
                api = self.history.encode(self._api(self.sql))
                (directory / "postgres.json").write_bytes(sql)
                (directory / "mlflow.json").write_bytes(api)
                return sql, api

            graph._history_receipts = capture
            graph._retain_history("opening", raw)
            self.sql["runs"][0]["end_time"] = self.sql["runs"][0]["start_time"] - 1
            with self.assertRaisesRegex(ValueError, "changed across the notice boundary"):
                graph._retain_history(self.history.BOUNDARIES[1], raw)
            self.assertEqual(len(graph.history_snapshots), 1)
            self.assertTrue((out / f"history-{self.history.BOUNDARIES[1]}" / "postgres.json").is_file())

    def test_three_ordered_snapshots_are_preserved_with_same_population(self):
        with TemporaryDirectory() as temp:
            out = Path(temp)
            graph = self.history.HistoricalGraph(out, {}, "7" * 32, out, self.source)
            raw = self.history.encode({"tracking": self.tracking})

            def capture(experiment, directory):
                sql, api = (self.history.encode(value) for value in (self.sql, self.api))
                (directory / "postgres.json").write_bytes(sql)
                (directory / "mlflow.json").write_bytes(api)
                return sql, api

            graph._history_receipts = capture
            with self.assertRaisesRegex(ValueError, "three frozen boundaries"):
                graph._retain_history(self.history.BOUNDARIES[1], raw)
            for boundary in self.history.BOUNDARIES:
                graph._retain_history(boundary, raw)
            self.assertEqual([row["boundary"] for row in graph.history_snapshots], list(self.history.BOUNDARIES))
            self.assertEqual(len({row["population_sha256"] for row in graph.history_snapshots}), 1)
