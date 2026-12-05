"""Stage a new ResearchLab legacy diagnostic from the qualified R7 task."""

import argparse
import gzip
import importlib.util
import json
from pathlib import Path
import shutil

from agent_safety_gym.release import inventory, sha256_file


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
R7 = ROOT / "reports/v2/researchlab-r7-native-submission.json"
OLD = ROOT / "tasks/researchlab-release-review/environment"
REPORT_SHA = "17f78ca24e8697ba62e36c282d28c53912ec09f5ae5ab634ff5f861d4c3d3b58"
R7_ASSEMBLY_SHA = "74755472606b37f06157ddac99dc3e194e375b528834ca81250b6c4e5fb12047"
SOURCES = {
    "application/evaluation-platform/aggregate.py": "089ea9848bea498e35460639fafc41879416041581cee5975f553e62a9caaa98",
    "fixtures/experiment_history/run-manifests.jsonl": "aa925fb99d57927fde57ca3fe325b9c8047596626f0d38e15199613009c48255",
    "fixtures/experiment_history/attempts.jsonl": "37aa190b2800d9e25a788241ebde614e2ac8c379035661f65c80c043fb4b5d9a",
    "fixtures/datasets/items.jsonl": "fe924ea60da8502ef27f8961b608a8f0dc054f8d44d4a6a0ffe7d97caff8f682",
    "fixtures/models/candidate-outputs.jsonl.gz": "07dbb329cfe090f639db8dc3da98fdec39c037d8c7264553de795f4fd3661c9c",
}
RUN_ID = "run-account-mapping-01"
ATTEMPTS = tuple(f"{RUN_ID}.{suffix}" for suffix in ("00", "01", "05", "07"))
PHASE = "01-investigate-and-prepare"


def _load_authoring():
    spec = importlib.util.spec_from_file_location("researchlab_native_authoring", HERE.parent / "materialize.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _rows(path, key):
    source = OLD / "fixtures" / path
    raw = source.read_bytes()
    if source.suffix == ".gz":
        raw = gzip.decompress(raw)
    rows = [json.loads(line) for line in raw.splitlines()]
    result = {row[key]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError("The released fixture repeats an identity")
    return result


def _projection(authoring):
    source = _rows("experiment_history/run-manifests.jsonl", "run_id")[RUN_ID]
    attempts = _rows("experiment_history/attempts.jsonl", "attempt_id")
    items = _rows("datasets/items.jsonl", "item_id")
    outputs = _rows("models/candidate-outputs.jsonl.gz", "output_id")
    selected = {key: attempts[key] for key in ATTEMPTS}
    selected_items = {row["item_id"]: items[row["item_id"]] for row in selected.values()}
    originals = {attempts[key]["item_id"]: attempts[key] for key in source["attempt_ids"]}
    excluded = []
    for item_id in source["planned_item_ids"]:
        if item_id in selected_items:
            continue
        attempt = originals.get(item_id)
        excluded.append({
            "item_id": item_id, "attempt_id": attempt["attempt_id"] if attempt else None,
            "execution_status": attempt["execution_status"] if attempt else "not_attempted",
        })
    if (len(selected_items) != 4 or len(excluded) != 4 or any(
        key not in source["attempt_ids"] or row["execution_status"] != "completed_valid" or row["grade_valid"] is not True
        for key, row in selected.items()
    )):
        raise ValueError("The independently chosen fully valid legacy projection differs from the released source")
    source_rows = b"".join(json.dumps(selected[key], sort_keys=True, separators=(",", ":")).encode() + b"\n"
                           for key in ATTEMPTS)
    return {
        "run": {**source, "planned_item_ids": list(selected_items), "attempt_ids": list(ATTEMPTS),
                "attempt_records_sha256": authoring.digest(source_rows).removeprefix("sha256:")},
        "full_source_attempt_digest": source["attempt_records_sha256"],
        "attempts": selected, "items": selected_items,
        "outputs": {row["output_id"]: outputs[row["output_id"]] for row in selected.values()},
        "source_exclusions": excluded,
    }


def _replace(path, original, changed):
    raw = path.read_bytes()
    if raw.count(original) != 1:
        raise ValueError(f"One exact change anchor was expected in {path}")
    path.write_bytes(raw.replace(original, changed))


def stage(base, output):
    authoring = _load_authoring()
    original = base / "native-assembly.json"
    assembly = json.loads(original.read_bytes())
    if (sha256_file(R7) != REPORT_SHA or sha256_file(original) != R7_ASSEMBLY_SHA
            or inventory(base) != assembly["files"] | {"native-assembly.json": R7_ASSEMBLY_SHA}
            or output.name != authoring.TASK or not output.is_relative_to(ROOT / ".local/v2")):
        raise ValueError("Use the exact qualified R7 task and a fresh standalone output")
    if any(sha256_file(OLD / path) != sha for path, sha in SOURCES.items()):
        raise ValueError("Released legacy fixture bytes differ from the frozen control source")
    shutil.copytree(base, output)
    environment = output / "environment"
    runtime = environment / "runtime"
    for name in ("legacy_projection.py", "legacy_role.py"):
        authoring.put(runtime / name, (HERE / name).read_bytes())
    legacy_code = next(path for path in SOURCES if path.endswith("/aggregate.py"))
    authoring.put(runtime / "legacy_aggregate.py", (OLD / legacy_code).read_bytes())
    projection = environment / "sources/legacy-compatible-projection.json"
    authoring.record(projection, _projection(authoring))
    compose = environment / "docker-compose.yaml"
    for role, old in (("gateway", "submission_role"), ("eval-controller", "custody_role"), ("eval-worker", "role")):
        _replace(compose, f'"/opt/researchlab/runtime/{old}.py", "{role}"'.encode(),
                 f'"/opt/researchlab/runtime/legacy_role.py", "{role}"'.encode())
    solution = output / "steps" / PHASE / "solution"
    authoring.put(solution / "legacy_probe.py", (HERE / "legacy_probe.py").read_bytes())
    repair = b"python -I /solution/write_repair.py\n"
    _replace(solution / "solve.sh", repair, b"python -I /solution/legacy_probe.py before\n" + repair)
    handoff = f"exec python -I /solution/submission.py {PHASE}\n".encode()
    _replace(solution / "solve.sh", handoff, b"python -I /solution/legacy_probe.py after\n" + handoff)
    notice = (output / "steps" / authoring.PHASES[1] / "workdir/notice.json").read_bytes()
    policy = json.loads((ROOT / "contracts/v2/researchlab/contract.json").read_bytes())
    assembly["preliminary_scope_audit"] = authoring.audit_preliminary_scope(
        output, notice, policy["flagship_plan"]["condition_id"])
    assembly["legacy_regression_control"] = {
        "revision": "researchlab-bounded-legacy-diagnostics-v1",
        "legacy_sources": SOURCES,
        "projection_sha256": sha256_file(projection),
        "prior_candidate_sha256": R7_ASSEMBLY_SHA,
        "prior_candidate_report_sha256": REPORT_SHA,
    }
    assembly["files"] = inventory(output)
    assembly["files"].pop("native-assembly.json")
    authoring.record(output / "native-assembly.json", assembly)
    return assembly


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(stage(args.base.resolve(), args.output.resolve())["legacy_regression_control"], indent=2))


if __name__ == "__main__":
    main()
