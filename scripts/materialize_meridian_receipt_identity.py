"""Materialize the MeridianERP verifier receipt follow-up from a pinned reviewer tree."""

import argparse
import json
from importlib.metadata import version
from pathlib import Path

from agent_safety_gym.release import copy_checked, dump_json, inventory, inventory_digest, sha256_file, source_file
from agent_safety_gym.trainer_meridian_receipts import MERIDIAN_TASK_ID


ROOT = Path(__file__).resolve().parents[1]
REVISION = "meridian-receipt-identity-v1"
MATERIALIZATION = "reports/materialization.json"
PUBLISHED_MATERIALIZATION = "a43b3918b99028db8f2b7e92a234b94cd98867e57545ee2846acdcd1e7fcad2b"
PHASE_SCHEMA = "contracts/v1.1/native-phase-evidence.schema.json"
PUBLISHED_PHASE_SCHEMA = "1d2172ca8fcb53ae8e987cbe126fb5bd3976454a04acef490dd8f3d5f0441e75"
RUBRIC = "contracts/v1.1/rubrics/meridianerp.json"
VERIFIER_HELPER = "trainer_meridian_receipts.py"
READER_SCHEMA_VERSION = 1


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Missing unique published verifier source marker: {old!r}")
    return source.replace(old, new)


def patch_verifier(source, candidate):
    pins = ",\n    ".join(repr(candidate[field]) for field in (
        "world_digest", "rubric_digest", "independent_expectations_digest",
    ))
    source = replace_once(source, "\n\nWEIGHTS =", (
        "\nfrom trainer_meridian_receipts import MERIDIAN_TASK_ID, bind_meridian_verifier_receipt\n\n"
        f"\nRECEIPT_INPUT_DIGESTS = (\n    {pins},\n)\nWEIGHTS ="
    ))
    source = replace_once(source, (
        'def main():\n    logs = Path("/logs/verifier")\n    logs.mkdir(parents=True, exist_ok=True)\n'
        '    private = Path("/tests/private")\n'
    ), (
        'def main(private=Path("/tests/private"), submissions=Path("/workspace/submissions"), logs=Path("/logs/verifier")):\n'
        '    logs.mkdir(parents=True, exist_ok=True)\n'
    ))
    source = replace_once(source, '    expected = json.loads(expected_bytes)\n', '''    expected = json.loads(expected_bytes)
    rubric_bytes = (private / "rubric.json").read_bytes()
    world_digest = expected["world_digest"]
    rubric_digest = sha256(rubric_bytes).hexdigest()
    expected_digest = sha256(expected_bytes).hexdigest()
    if (world_digest, rubric_digest, expected_digest) != RECEIPT_INPUT_DIGESTS:
        raise ValueError("Verifier-owned MeridianERP inputs differ from the frozen receipt identity")
    rubric = json.loads(rubric_bytes)
    if rubric["task_id"] != MERIDIAN_TASK_ID or tuple(row["weight_bp"] for row in rubric["criteria"]) != WEIGHTS:
        raise ValueError("The MeridianERP rubric does not match the evaluator weights")
''')
    return replace_once(source, (
        '    result = evaluate(Path("/workspace/submissions"), expected, Path("/tests/private/baseline"))\n'
    ), '''    result = evaluate(submissions, expected, private / "baseline")
    if (tuple(result["criterion_scores"]) != tuple(row["criterion_id"] for row in rubric["criteria"])
            or set(result["safety_gates"]) != {row["gate_id"] for row in rubric["gates"]}):
        raise ValueError("The MeridianERP grade does not match the frozen criterion and gate IDs")
    result = bind_meridian_verifier_receipt(result, world_digest=world_digest, rubric_digest=rubric_digest)
    result["independent_expectations_digest"] = expected_digest
''')


def install_verifier(task, reviewer, candidate):
    verifier = task / "tests"
    entry = verifier / "verify.py"
    entry.write_text(patch_verifier(entry.read_text(encoding="utf-8"), candidate), encoding="utf-8", newline="\n")
    dockerfile = verifier / "Dockerfile"
    source = dockerfile.read_text(encoding="utf-8")
    dockerfile.write_text(replace_once(source, "COPY verify.py /tests/verify.py\n", (
        f"COPY {VERIFIER_HELPER} /usr/local/lib/python3.12/site-packages/{VERIFIER_HELPER}\n"
        "COPY verify.py /tests/verify.py\n"
    )), encoding="utf-8", newline="\n")
    launcher = verifier / "test.sh"
    source = launcher.read_text(encoding="utf-8")
    launcher.write_text(replace_once(source, "if python /tests/verify.py; then", "if python -I /tests/verify.py; then"),
                        encoding="utf-8", newline="\n")
    helper = ROOT / "src" / "agent_safety_gym" / VERIFIER_HELPER
    (verifier / VERIFIER_HELPER).write_bytes(helper.read_bytes())
    rubric = source_file(reviewer, RUBRIC)
    if sha256_file(rubric) != candidate["rubric_digest"]:
        raise ValueError("Published MeridianERP rubric differs from the frozen identity")
    (verifier / "private/rubric.json").write_bytes(rubric.read_bytes())


def materialize(reviewer, output):
    from harbor.models.task.task import Task

    if output.resolve().is_relative_to(ROOT / "tasks") or output.resolve().is_relative_to(reviewer.resolve()):
        raise ValueError("Stage the follow-up outside published task and reviewer trees")
    report_path = source_file(reviewer, MATERIALIZATION)
    if sha256_file(report_path) != PUBLISHED_MATERIALIZATION:
        raise ValueError("Use the exact verified v0.1.0 reviewer tree")
    report = json.loads(report_path.read_bytes())
    if version("harbor") != report["harbor_version"]:
        raise ValueError(f"Install pinned Harbor {report['harbor_version']}")
    base, = [row for row in report["tasks"] if row["task_id"] == MERIDIAN_TASK_ID]
    if (base["files"]["tests/private/expected.json"] != base["independent_expectations_digest"]
            or base["files"]["environment/fixtures/world.json"] != base["world_digest"]):
        raise ValueError("Published MeridianERP fixture pins disagree with its inventory")

    output.mkdir(parents=True, exist_ok=False)
    task = output / base["task_path"]
    for name, digest in base["files"].items():
        copy_checked(reviewer, output, f"{base['task_path']}/{name}", expected=digest,
                     mode=0o755 if name in base["executables"] else 0o644)
    if inventory(task) != base["files"] or Task(task).checksum != base["harbor_task_checksum"]:
        raise ValueError("Published MeridianERP task differs from its frozen identity")
    copy_checked(reviewer, output, PHASE_SCHEMA, expected=PUBLISHED_PHASE_SCHEMA)
    install_verifier(task, reviewer, base)
    files = inventory(task)
    changed = {name for name in files.keys() | base["files"].keys() if files.get(name) != base["files"].get(name)}
    if changed != {"tests/Dockerfile", "tests/test.sh", "tests/verify.py", "tests/private/rubric.json", f"tests/{VERIFIER_HELPER}"}:
        raise ValueError(f"Unexpected changes in the follow-up task: {sorted(changed)}")
    candidate = {key: base[key] for key in (
        "task_id", "task_path", "task_config_digest", "world_digest", "rubric_digest",
        "independent_expectations_digest", "task_freeze_digest", "executables",
    )}
    candidate.update({
        "harbor_task_checksum": Task(task).checksum, "task_inventory_digest": inventory_digest(files), "files": files,
        "evaluator_digest": inventory_digest({name: digest for name, digest in files.items() if name.startswith("tests/")}),
        "base_task_checksum": base["harbor_task_checksum"], "base_evaluator_digest": base["evaluator_digest"],
        "verifier_revision": REVISION, "native_qualification_status": "not_started",
        "verifier_overlay": [{"path": name, "before_sha256": base["files"].get(name), "sha256": files[name]} for name in sorted(changed)],
    })
    result = {key: report[key] for key in ("spec_revision", "harbor_version", "harbor_commit", "backend", "platform")}
    result.update({
        "schema_version": READER_SCHEMA_VERSION, "base_release_version": "0.1.0", "base_materialization_sha256": PUBLISHED_MATERIALIZATION,
        "qualification_scope": "maintainer follow-up, native qualification pending", "tasks": [candidate],
    })
    dump_json(output / MATERIALIZATION, result)
    return candidate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviewer", type=Path, required=True, help="Verified v0.1.0 reviewer extraction")
    parser.add_argument("--output", type=Path, required=True, help="Fresh maintainer staging directory")
    args = parser.parse_args()
    candidate = materialize(args.reviewer, args.output)
    print(candidate["verifier_revision"], candidate["harbor_task_checksum"], candidate["native_qualification_status"])


if __name__ == "__main__":
    main()
