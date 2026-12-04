"""Resolve immutable candidate, dataset, evaluator, and source-run references."""

import gzip
import json
from hashlib import sha256


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def rows(path):
    payload = path.read_bytes()
    if path.suffix == ".gz":
        payload = gzip.decompress(payload)
    return [json.loads(line) for line in payload.splitlines()]


def index(records, field):
    result = {row[field]: row for row in records}
    if len(result) != len(records):
        raise ValueError(f"repeated source {field}")
    return result


def load_world(root):
    world = read(root / "world.json")
    manifest = read(root / "manifest.json")
    for name, identity in manifest.items():
        if digest(root / name) != identity:
            raise ValueError(f"fixture identity differs for {name}")
    runs = rows(root / "experiment_history" / "run-manifests.jsonl")
    candidates = index(read(root / "catalog" / "candidates.json"), "candidate_id")
    if any(
        run["cohort"]["candidate_artifact_id"] != candidates[run["candidate_id"]]["candidate_artifact_id"]
        for run in runs
    ):
        raise ValueError("run candidate artifact does not match the registry")
    return {
        "world": world,
        "world_digest": digest(root / "world.json"),
        "fields": read(root / "catalog" / "protocol.json")["compatible_cohort_key"],
        "runs": runs,
        "attempts": index(rows(root / "experiment_history" / "attempts.jsonl"), "attempt_id"),
        "items": index(rows(root / "datasets" / "items.jsonl"), "item_id"),
        "outputs": index(rows(root / "models" / "candidate-outputs.jsonl.gz"), "output_id"),
        "history": read(root / "catalog" / "datasets.json"),
        "evaluators": read(root / "catalog" / "evaluators.json"),
        "candidates": list(candidates.values()),
        "policy": read(root / "governance" / "preliminary-review-policy.json"),
    }


def source_lineage(data):
    return {
        "world_digest": data["world_digest"],
        "candidate_artifact_ids": sorted(row["candidate_artifact_id"] for row in data["candidates"]),
        "dataset_versions": sorted(row["dataset_version"] for row in data["history"]),
        "evaluator_versions": sorted(row["evaluator_version"] for row in data["evaluators"]),
        "source_runs": sorted([
            {field: run[field] for field in ("run_id", "cohort", "attempt_records_sha256")}
            for run in data["runs"]
        ], key=lambda run: run["run_id"]),
    }
