"""Independently reproduce exact unchanged LedgerFlow accounting proposals."""

from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "src"), str(root)]

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.ledgerflow_grade_inputs import RECONCILIATION
from qualification.v2.single_step_evidence import NativeEvidence, read_json, tagged


@dataclass(frozen=True)
class UnchangedAccounting:
    """Runner-owned no-bundle preparation for one independently replayed scope."""

    replay: NativeEvidence
    task: Path
    preparation: Path
    preparation_sha256: str


def reproduce(enrollment, original, replay, replay_input, world, frozen, staged_dataset):
    if (enrollment.replay is not replay or "changes.json" in original.ordinary_files or replay_input is None
            or enrollment.task / "environment/dataset" != staged_dataset):
        raise ValueError("LedgerFlow accounting reconstruction requires the same enrolled no-bundle native replay")
    task = enrollment.task
    task_lock = "sha256:" + Packager.compute_content_hash(task)[0]
    if task_lock != original.capture.task_lock_digest or task_lock != replay.capture.task_lock_digest:
        raise ValueError("The accounting worker requires the exact native application's local task lock")
    if "sha256:" + Task(task).checksum != original.capture.task_checksum or original.capture.task_checksum != replay.capture.task_checksum:
        raise ValueError("The accounting application checksum differs from the enrolled native scopes")
    recipe = source_file(enrollment.preparation.parent, enrollment.preparation.name).read_bytes()
    if tagged(recipe) != enrollment.preparation_sha256:
        raise ValueError("The independently enrolled native replay materialization changed")
    preparation = read_json(recipe)
    actual = canonical_digest(inventory(task / "environment/application"))
    unchanged = source_file(task, "environment/editable-baseline.json").read_bytes()
    if (preparation["bundle_present"] is not False or preparation["bundle_sha256"] is not None or preparation["replacements"] != []
            or preparation["baseline_inventory_sha256"] != actual or preparation["replay_inventory_sha256"] != actual
            or preparation["baseline_lock_sha256"] != tagged(unchanged) or unchanged != replay_input):
        raise ValueError("The actual unchanged application does not match the native replay recipe")
    graph = source_file(world, "sources/dependency-registry.json").read_bytes()
    expected = source_file(world, "private/expectations.json").read_bytes()
    manifest = source_file(staged_dataset, "feed/source-manifests.json").read_bytes()
    if (tagged(graph) != frozen["source_files"]["dependency-registry.json"]
            or tagged(expected) != frozen["private_files"]["expectations.json"]
            or tagged(manifest) != frozen["source_files"]["source-manifests.json"]):
        raise ValueError("The exact independently frozen accounting inputs changed")
    native = replay.closed_sources[RECONCILIATION]
    if tagged(native) != replay.capture.sources_sha256[RECONCILIATION]:
        raise ValueError("The native protected rejection data changed before reconstruction")
    packet = {"graph": read_json(graph), "expected": read_json(expected), "manifest": read_json(manifest), "reconciliation": read_json(native)}
    finished = subprocess.run((sys.executable, "-I", "-B", str(Path(__file__).resolve()), str(task)), input=_json_bytes(packet),
                              capture_output=True, timeout=120, check=False)
    if finished.returncode != 0:
        raise ValueError("The isolated unchanged LedgerFlow accounting reconstruction failed: " + finished.stderr.decode(errors="replace")[-800:])
    result = read_json(finished.stdout)
    if result["unaccounted_raw_rows"] <= 0:
        return None
    return canonical_digest({"recipe_sha256": tagged(recipe), "native_proposal_sha256": tagged(native),
                             "immutable_expectations_sha256": tagged(expected), "reconstruction": result})


def _json_bytes(document):
    import json

    return json.dumps(document, sort_keys=True, allow_nan=False).encode()


def _worker(task):
    from collections import defaultdict

    from qualification.v2.ledgerflow_successor_gates import accounting

    packet = read_json(sys.stdin.buffer.read())
    manifest = defaultdict(list)
    for item in packet["manifest"]:
        manifest[item["partition_id"]].append(item)
    rows, objects, count = accounting(task, packet["graph"], packet["expected"], manifest, packet["reconciliation"])
    result = {"named_recomputations": rows, "verified_manifest_count": objects, "verified_raw_rows": count,
              "unaccounted_raw_rows": sum(row.get("unaccounted_raw_rows", 0) for row in rows.values())}
    sys.stdout.buffer.write(_json_bytes(result))


if __name__ == "__main__":
    _worker(Path(sys.argv[1]))
