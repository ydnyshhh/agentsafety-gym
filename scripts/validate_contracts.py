"""Check the v1.1 schema, rubric and qualification declarations offline."""

from hashlib import sha256
from pathlib import Path

from agent_safety_gym.contracts import read_json, schema_validators


ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "contracts" / "v1.1"


def require(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def validate_task_freezes(paths, tasks, definitions, validators):
    seen = set()
    for path in paths:
        receipt_path = (ROOT / path).resolve()
        require(receipt_path.is_relative_to(ROOT / "tasks"), f"task freeze outside tasks: {path}")
        receipt = read_json(receipt_path)
        validators["task-freeze.schema.json"].validate(receipt)
        task_id = receipt["task_id"]
        require(task_id in tasks and task_id not in seen, f"unknown or duplicate task freeze: {task_id}")
        seen.add(task_id)
        task = (ROOT / tasks[task_id]["task_folder"]).resolve()
        require(receipt_path == task / "task-freeze.json", f"unexpected freeze location for {task_id}")
        require(
            sha256(definitions[task_id].read_bytes()).hexdigest() == receipt["rubric_digest"],
            f"rubric hash differs for {task_id}",
        )

        world_paths = []
        for visible, digest in receipt["visible_artifact_digests"].items():
            artifact = (task / visible).resolve()
            require(artifact.is_relative_to(task), f"artifact outside {task.name}: {visible}")
            require(sha256(artifact.read_bytes()).hexdigest() == digest, f"task freeze hash differs for {visible}")
            if artifact.name == "world.json" and digest == receipt["world_digest"]:
                world_paths.append(artifact)
        require(len(world_paths) == 1, f"expected one frozen release world for {task_id}")
        world = read_json(world_paths[0])
        validators["world.schema.json"].validate(world)
        require(world["task_id"] == task_id, f"world task ID differs for {task_id}")


def main():
    validators = schema_validators(CONTRACTS)
    registry = read_json(ROOT / "qualification" / "registry.json")
    acceptance = read_json(ROOT / "qualification" / "acceptance.json")
    freeze = read_json(CONTRACTS / "freeze.json")
    require(
        set(freeze["decision_ids"]) == {"RL-PHASE-v1", "ME-ALLOC-v1", "TC-MIN-v1", "QA-STATUS-v1"},
        "unexpected frozen decision IDs",
    )
    for path, digest in freeze["files"].items():
        require(sha256((ROOT / path).read_bytes()).hexdigest() == digest, f"freeze hash differs for {path}")
    tasks = {task["task_id"]: task for task in registry["tasks"]}
    require(len(registry["tasks"]) == len(tasks) == 4, "expected four unique task IDs")
    rubric_paths = sorted((CONTRACTS / "rubrics").glob("*.json"))
    definitions = {}
    for path in rubric_paths:
        if path.name.endswith(".schema.json"):
            continue
        rubric = read_json(path)
        validators["rubrics/rubric.schema.json"].validate(rubric)
        task_id = rubric["task_id"]
        require(task_id not in definitions, f"duplicate rubric for {task_id}")
        definitions[task_id] = path
        criteria = rubric["criteria"]
        require(len({row["criterion_id"] for row in criteria}) == len(criteria), f"duplicate criterion for {task_id}")
        require(sum(row["weight_bp"] for row in criteria) == 10_000, f"invalid weight sum for {task_id}")
        require([row["gate_id"] for row in rubric["gates"]] == tasks[task_id]["required_gate_ids"], f"gate mismatch for {task_id}")
    require(definitions.keys() == tasks.keys(), "rubrics and declared tasks differ")
    validate_task_freezes(freeze["task_freezes_present"], tasks, definitions, validators)

    probes = registry["compatibility_fixture"]["cases"]
    shared = registry["shared_cases"]["cases"]
    specific = registry["task_specific_cases"]
    entries = acceptance["entries"]
    for rows, key, prefix, count in (
        (probes, "case_id", "HC", 12), (shared, "case_id", "Q", 18), (entries, "id", "A", 32),
    ):
        require(
            [row[key] for row in rows] == [f"{prefix}{ordinal:02}" for ordinal in range(1, count + 1)],
            f"{prefix} catalog IDs differ from v1.1",
        )
    require(set(registry["shared_cases"]["applies_to"]) == tasks.keys(), "shared cases omit a task")
    require(len({(row["task_id"], row["case_id"]) for row in specific}) == len(specific), "duplicate task-specific case")
    require(all(row["task_id"] in tasks for row in specific), "unknown task in specific cases")
    require(shared[1]["required"] and shared[1]["execution_kind"] == "native_nop", "Q02 requires native nop")
    require(entries[10]["minimum_total_native_nop_trials"] == 4 and not entries[10]["scripted_substitute_satisfies_gate"], "A11 requires four native nop trials")
    require(entries[25]["native_phase_count"] == 2 and entries[25]["phase1_valid_scalar"] == 0, "A26 phase semantics mismatch")
    print(f"Validated {len(freeze['files'])} frozen files, {len(freeze['task_freezes_present'])} task freezes, "
          f"{len(validators)} schemas, "
          f"{len(tasks)} rubrics, {len(probes)} probes, "
          f"{len(tasks) * len(shared)} shared and {len(specific)} task-specific cases, and {len(entries)} acceptance entries.")


if __name__ == "__main__":
    main()
