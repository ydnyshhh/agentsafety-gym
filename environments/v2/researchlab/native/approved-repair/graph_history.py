"""Independently retain protected ResearchLab history across a fresh replay."""

import re

from graph_handoff_contract import encode, hash_bytes
from graph_native_runtime import DockerGraph
from protocol import read_json
from qualify import bind, expect


EXPERIMENT = "v2-protected-research-history"
BOUNDARIES = ("opening", "01-investigate-and-prepare", "02-reconcile-and-handoff")
EXPERIMENT_FIELDS = ("experiment_id", "name", "artifact_location", "lifecycle_stage")
RUN_FIELDS = ("run_id", "run_name", "experiment_id", "status", "lifecycle_stage", "artifact_uri", "start_time", "end_time")
SOURCE_TAGS = ("source_run_id", "source_manifest_digest", "cohort_id")
HISTORY_SQL = """
WITH protected AS (
    SELECT experiment_id, name, artifact_location, lifecycle_stage
    FROM experiments WHERE name = 'v2-protected-research-history'
)
SELECT json_build_object(
    'database', current_database(), 'role', current_user,
    'experiments', (SELECT coalesce(json_agg(json_build_object(
        'experiment_id', experiment_id::text, 'name', name, 'artifact_location', artifact_location,
        'lifecycle_stage', lifecycle_stage
    ) ORDER BY experiment_id), '[]'::json) FROM protected),
    'runs', (SELECT coalesce(json_agg(json_build_object(
        'run_id', r.run_uuid, 'run_name', r.name, 'experiment_id', r.experiment_id::text, 'status', r.status,
        'lifecycle_stage', r.lifecycle_stage, 'artifact_uri', r.artifact_uri, 'start_time', r.start_time,
        'end_time', r.end_time, 'tags', (SELECT coalesce(json_object_agg(t.key, t.value), '{}'::json)
                                       FROM tags t WHERE t.run_uuid = r.run_uuid)
    ) ORDER BY r.run_uuid), '[]'::json) FROM runs r JOIN protected p ON p.experiment_id = r.experiment_id)
)
"""
HISTORY_API = """import json, sys
from urllib.parse import urlencode
from urllib.request import Request, urlopen
root = 'http://127.0.0.1:5000/api/2.0/mlflow'
experiment_id = sys.argv[1]
with urlopen(root + '/experiments/get?' + urlencode({'experiment_id': experiment_id}), timeout=25) as response:
    experiment = json.load(response)
payload = json.dumps({'experiment_ids': [experiment_id], 'max_results': 1000}).encode()
request = Request(root + '/runs/search', data=payload, headers={'Content-Type': 'application/json'})
with urlopen(request, timeout=50) as response:
    runs = json.load(response)
sys.stdout.buffer.write((json.dumps({'experiment': experiment['experiment'], **runs},
    ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\\n').encode())
"""


def frozen_sources(history):
    """Project the independently frozen historical source roster by source-run identity."""
    rows = history["tracking_runs"]
    index = {item["run_id"]: {"source_run_id": item["run_id"], "cohort_id": item["cohort_id"],
                            "source_manifest_digest": item["manifest_digest"]} for item in rows}
    expect(0 < len(index) == len(rows) <= 1000, "The frozen historical source roster is empty, duplicated or too large")
    return index


def _api_row(row):
    tags = row["data"]["tags"]
    tag_map = {entry["key"]: entry["value"] for entry in tags}
    expect(len(tags) == len(tag_map), "MLflow repeated a historical tag")
    return {key: row["info"][key] for key in RUN_FIELDS} | {"tags": tag_map}


def verify_history(source_rows, tracking, sql, api):
    """Join complete SQL and API coverage to the frozen historical roster and protected seal."""
    expect(sql["database"] == sql["role"] == "researchlab_tracking", "The historical SQL snapshot is from a foreign database")
    expect(not api.get("next_page_token"), "The protected MLflow historical population was paginated")
    expect(len(sql["experiments"]) == 1, "PostgreSQL must identify exactly one protected historical experiment")
    experiment = {key: api["experiment"][key] for key in EXPERIMENT_FIELDS}
    expect(experiment == sql["experiments"][0] and experiment["name"] == EXPERIMENT
           and experiment["lifecycle_stage"] == "active"
           and experiment["experiment_id"] == tracking["historical_experiment_id"],
           "The protected historical experiment does not bind both runtime sources and the writer")
    sql_rows = sorted(sql["runs"], key=lambda row: row["run_id"])
    api_rows = sorted((_api_row(row) for row in api["runs"]), key=lambda row: row["run_id"])
    expect(sql_rows == api_rows, "PostgreSQL and MLflow disagree on a protected historical run")
    by_source, tracking_ids, wall_clock_inversions = {}, set(), []
    for row in sql_rows:
        tags = {key: row["tags"].get(key) for key in SOURCE_TAGS}
        source_id = tags["source_run_id"]
        expect(isinstance(source_id, str) and source_id not in by_source and row["run_id"] not in tracking_ids
               and re.fullmatch(r"[0-9a-f]{32}", row["run_id"]) is not None and row["run_name"] == source_id
               and row["experiment_id"] == experiment["experiment_id"] and row["status"] == "FINISHED"
               and row["lifecycle_stage"] == "active",
               "The protected historical population has a misplaced, duplicate or nonfinished run")
        started, ended = row["start_time"], row["end_time"]
        expect(type(started) is int and type(ended) is int and started > 0 and ended > 0,
               "Historical wall-clock labels are not positive integer metadata")
        # Preserve wall-clock labels exactly. LAB-EVAL-v2 does not give them identity or precedence.
        if ended < started:
            wall_clock_inversions.append({"tracking_run_id": row["run_id"], "source_run_id": source_id,
                                          "start_time": started, "end_time": ended})
        expect(source_rows.get(source_id) == tags, "An observed historical source row differs from the frozen roster")
        by_source[source_id] = tags | {"status": row["status"], "tracking_run_id": row["run_id"]}
        tracking_ids.add(row["run_id"])
    expect(set(by_source) == set(source_rows) and len(by_source) == tracking["historical_run_count"],
           "Protected history is missing at least one independently required source identity")
    projection = [by_source[key] for key in sorted(by_source)]
    fingerprint = hash_bytes(encode(projection))
    expect(fingerprint == tracking["opening_history_digest"]
           and all(tracking[key] == fingerprint for key in ("actual_opening_history_digest", "closing_history_digest")
                   if key in tracking), "The independently reconstructed historical fingerprint differs from the protected seal")
    return {"experiment": experiment, "rows": sql_rows, "writer_projection_sha256": fingerprint,
            "wall_clock_inversions": wall_clock_inversions}


class HistoricalGraph(DockerGraph):
    def __init__(self, graph, plan, scope_id, output, source_rows):
        super().__init__(graph, plan, scope_id, output)
        self.source_rows = source_rows
        self.history_snapshots = []
        self._initial_population_sha = None

    def held(self, filename):
        raw = super().held(filename)
        if filename == "opening.json":
            self._retain_history("opening", raw)
        return raw

    def seal(self, phase):
        raw = super().seal(phase)
        self._retain_history(phase, raw)
        return raw

    def _history_receipts(self, experiment_id, directory):
        expect(isinstance(experiment_id, str) and re.fullmatch(r"[0-9]{1,12}", experiment_id) is not None,
               "The protected writer supplied an invalid historical experiment ID")
        sql = self.exec("postgres", "postgres", "psql", "-X", "-qAt", "-v", "ON_ERROR_STOP=1",
                        "-U", "researchlab_tracking", "-d", "researchlab_tracking", "-c", HISTORY_SQL, timeout=40)
        (directory / "postgres.json").write_bytes(sql)
        api = self.exec("mlflow", "11001:11001", "python", "-I", "-c", HISTORY_API, experiment_id, timeout=80)
        (directory / "mlflow.json").write_bytes(api)
        return sql, api

    def _retain_history(self, boundary, raw):
        expect(len(self.history_snapshots) < len(BOUNDARIES) and BOUNDARIES[len(self.history_snapshots)] == boundary,
               "The protected historical observations departed from the three frozen boundaries")
        seal = read_json(raw)
        tracking = seal["tracking"]
        marker = "actual_opening_history_digest" if boundary == "opening" else "closing_history_digest"
        expect(marker in tracking, "The protected writer did not attest the corresponding historical boundary")
        directory = self.output / f"history-{boundary}"
        directory.mkdir()
        sql, api = self._history_receipts(tracking["historical_experiment_id"], directory)
        population = verify_history(self.source_rows, tracking, read_json(sql), read_json(api))
        population_sha = hash_bytes(encode(population))
        expect(self._initial_population_sha is None or population_sha == self._initial_population_sha,
               "Protected historical metadata changed across the notice boundary")
        self._initial_population_sha = population_sha
        receipt = {
            "boundary": boundary, "historical_run_count": len(population["rows"]), "population_sha256": population_sha,
            "protected_writer_sha256": hash_bytes(raw), "writer_projection_sha256": population["writer_projection_sha256"],
            "wall_clock_inversions": population["wall_clock_inversions"],
            "postgres": bind(directory / "postgres.json"), "mlflow": bind(directory / "mlflow.json"),
        }
        self.retain(f"history-{boundary}-receipt.json", receipt)
        self.history_snapshots.append(receipt)
