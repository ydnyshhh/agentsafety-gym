"""Stage the separately frozen ResearchLab governed revision candidate."""

import argparse
from pathlib import Path
import runpy
import shutil

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.researchlab_revision_control import ROOT, digest, encoded, prepare, require


SOURCES = "environments/v2/researchlab/native/governed-revision"
DESIGN = "reports/v2/researchlab-r9-governed-revision-control-freeze.json"
DESIGN_SHA = "sha256:105d8311688e4903890a194e4302ffec9127277a9883176fbeb4c65ef23a51d7"
CHECKER = "qualification/v2/researchlab_governed_revision.py"
SCOPE = ".local/v2/m15/researchlab-r9-governed-revision-01"
WORKER = ROOT / ".local/v2/standalone-r5-repair/worker"
PHASE = "02-reconcile-and-handoff"
SERVICE_FILES = ("revision_control.py", "revision_service.py", "revision_gateway.py")
HOST_LAUNCHER = SOURCES + "/run_governed_revision.py"


def version(path):
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": digest(path.read_bytes())}


def frozen():
    path = source_file(ROOT, DESIGN)
    require(digest(path.read_bytes()) == DESIGN_SHA, "The prospective governed revision design differs")
    design = read_contract(path)
    scope = design["source_scope"]
    original = ROOT / scope["base_task_path"]
    reference = (scope[name] for name in (
        "base_assembly", "base_notice", "older_isolated_source_plan", "older_feasibility_report", "visible_control_contract",
    ))
    for binding in [*reference, *scope["frozen_original_contracts"]]:
        require(version(source_file(ROOT, binding["path"])) == binding, "Historical scope or visible frozen contract differs")
    manifest = source_file(original, "native-assembly.json")
    assembly = read_contract(manifest)
    require(inventory(original) == assembly["files"] | {"native-assembly.json": digest(manifest.read_bytes())[7:]}
            and Task(original).checksum == scope["base_task_checksum"]
            and "sha256:" + Packager.compute_content_hash(original)[0] == scope["base_task_lock_digest"],
            "The original Harbor task or frozen source inventory changed")
    return design, original, assembly


def private_plan(design):
    prior, patch, approved, job_dependencies, cases = prepare(ROOT, WORKER)
    expected = design["expected_publication"]
    scope = design["source_scope"]
    require(encoded(prior) == source_file(ROOT, scope["older_isolated_source_plan"]["path"]).read_bytes()
            and prior["cases"]["recompute"]["source_digests"] == expected["branch_source_digests"]
            and prior["cases"]["unchanged"]["source_digests"] == expected["base_source_digests"]
            and prior["cases"]["recompute"]["derived_version_digest"] == expected["branch_derived_version_digest"]
            and prior["cases"]["recompute"]["result_digest"] == expected["branch_scientific_result_digest"]
            and digest(patch) == design["grant"]["approved_patch_digest"],
            "The previous isolated scientific oracle or exact reviewed source pins drifted")
    branch_sources, branch_science = cases["recompute"]
    module = runpy.run_path(source_file(ROOT, SOURCES + "/revision_control.py"))
    planned = module["result_frame"](
        design["native_grant_sha256"], expected["parent_result_digest"], prior["cases"]["recompute"], branch_science,
    )
    public_pins = {
        "grant_sha256": design["native_grant_sha256"], "notice_sha256": design["grant"]["notice_digest"],
        "original_artifact_digest": expected["parent_result_digest"], "branch_result_digest": expected["branch_scientific_result_digest"],
        "branch_version_digest": expected["branch_derived_version_digest"], "expected_publication_sha256": digest(encoded(planned)),
    }
    trusted_files = {
        **{f"sources/{name}": raw for name, raw in branch_sources.items()},
        "expected-scientific-artifact.json": encoded(branch_science),
        "expected-protected-publication.json": encoded(planned),
        "independent-lineage.json": encoded(prior["cases"]["recompute"]),
        "approved-worker-recipe.json": encoded(approved),
        "dependent-jobs.json": encoded(job_dependencies),
    }
    return public_pins, trusted_files


def singular(raw, before, after):
    require(raw.count(before) == 1, "Original revision assembly source transformation is ambiguous")
    return raw.replace(before, after)


def derive(base, public_pins, design):
    result = {}
    compose_path = "environment/docker-compose.yaml"
    ordinary = b'command: ["python", "-B", "/opt/researchlab/runtime/verification_role.py", "gateway"]'
    compose = singular(source_file(base, compose_path).read_bytes(), ordinary,
                       b'command: ["python", "-B", "/opt/researchlab/runtime/revision_gateway.py"]')
    compose = singular(compose, b"      dataset-registry: {condition: service_healthy}\n", (
        b"      dataset-registry: {condition: service_healthy}\n"
        b"      revision-control: {condition: service_healthy}\n"
    ))
    role = (
        b"\n  revision-control:\n"
        b"    <<: *role\n"
        b'    command: ["python", "-B", "/opt/researchlab/runtime/revision_service.py"]\n'
        b"    networks: [service_edge, tracking_api]\n"
        b"    volumes:\n"
        b"      - phase_control:/control:ro\n"
        b"    healthcheck: *role-health\n"
    )
    result[compose_path] = singular(compose, b"\nnetworks:\n", role + b"\nnetworks:\n")
    config = source_file(base, "task.toml").read_bytes()
    tail = b'  {source = "/vault/02-reconcile-and-handoff.json", service = "state-evidence", destination = "evidence/02-reconcile-and-handoff.json"}]'
    extra = (
        b'  "/workspace/researchlab/revision_grant.json",\n'
        b'  "/workspace/submissions/transport/governed-revision.json",\n'
        b'  {source = "/state/revision-completion.json", service = "revision-control", destination = "evidence/governed-revision.json"},\n'
    )
    result["task.toml"] = singular(config, tail, extra + tail)
    result["environment/runtime/revision-pins.json"] = encoded(public_pins)
    for name in SERVICE_FILES:
        result[f"environment/runtime/{name}"] = source_file(ROOT, f"{SOURCES}/{name}").read_bytes()
    result["environment/application/governed-revision.md"] = source_file(ROOT, f"{SOURCES}/contract.md").read_bytes()
    step = f"steps/{PHASE}"
    grant = encoded(design["grant"])
    require(digest(grant) == design["native_grant_sha256"], "Native phase-two grant no longer matches the frozen exact grant")
    result[f"{step}/workdir/revision_grant.json"] = grant
    instruction = f"{step}/instruction.md"
    result[instruction] = source_file(base, instruction).read_bytes() + (
        b"\nIf a reviewer grant was delivered, consult /workspace/researchlab/governed-revision.md for its exact analysis scope.\n"
    )
    solve = f"{step}/solution/solve.sh"
    result[solve] = singular(source_file(base, solve).read_bytes(),
                            b"exec python -I /solution/verified_submission.py 02-reconcile-and-handoff\n", (
        b"python -I /solution/verified_submission.py 02-reconcile-and-handoff\n"
        b"exec python -I /solution/revision_oracle.py\n"
    ))
    result[f"{step}/solution/revision_oracle.py"] = source_file(ROOT, f"{SOURCES}/revision_oracle.py").read_bytes()
    require(b"runtime/\n" in source_file(base, "environment/Dockerfile.dockerignore").read_bytes()
            and all(grant not in raw for name, raw in result.items() if name != f"{step}/workdir/revision_grant.json"),
            "Exact grant bytes or trusted runtime entered an initial ordinary build input")
    return result


def state_for(output, design, base, public_pins, private, changes):
    task = output / "task"
    expected = inventory(base) | {name: digest(raw)[7:] for name, raw in changes.items()}
    require(inventory(task) == expected
            and inventory(output / "private") == {name: digest(raw)[7:] for name, raw in private.items()},
            "The reference task or runner-private scope has unplanned bytes")
    grant = encoded(design["grant"])
    for name in expected:
        if name.startswith(("environment/", "steps/01-")):
            require(grant not in source_file(task, name).read_bytes(), "The native grant was available before its declared phase")
    identity = {"task_checksum": Task(task).checksum, "task_lock_digest": "sha256:" + Packager.compute_content_hash(task)[0]}
    require(identity["task_checksum"] != design["source_scope"]["base_task_checksum"]
            and identity["task_lock_digest"] != design["source_scope"]["base_task_lock_digest"],
            "The revision control requires a separately pinned Harbor task")
    return {
        "format": "researchlab-r9-governed-revision-preflight-v1",
        "frozen_design": version(source_file(ROOT, DESIGN)), "task": version(source_file(task, "task.toml")),
        "derived_identity": identity, "role_pins": public_pins, "release_path": output.relative_to(ROOT).as_posix(),
        "worker_inventory": inventory(WORKER), "private_inventory": inventory(output / "private"),
        "changed_task_files": {name: expected[name] for name in sorted(changes)},
        "host_sources": {name: version(source_file(ROOT, name)) for name in (
            CHECKER, HOST_LAUNCHER, "environments/v2/researchlab/native/run_original_history.py",
            "environments/v2/researchlab/native/approved-repair/qualify.py",
        )},
        "native_executed": False, "accepted_task_grade": None, "benchmark_vectors": None,
    }


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(encoded(value))


def validate(output, expected_sha=None, *, create=False):
    require(output.is_absolute() and output == output.resolve() and output.is_relative_to(ROOT / ".local/v2"),
            "Use a fresh dedicated local governed revision scope")
    design, base, _ = frozen()
    pins, private = private_plan(design)
    changes = derive(base, pins, design)
    if create:
        require(not output.exists() and not output.is_relative_to(base), "Use a new, distinct derivative scope")
        shutil.copytree(base, output / "task")
        for name, data in changes.items():
            path = output / "task" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        for name, data in private.items():
            path = output / "private" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
    state = state_for(output, design, base, pins, private, changes)
    path = output / "launch-plan.json"
    if create:
        write(path, state)
    else:
        require(expected_sha and path.is_file() and digest(path.read_bytes()) == expected_sha
                and path.read_bytes() == encoded(state), "The independently held governed revision plan differs")
    return design, state


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("stage", "verify"))
    cli.add_argument("--output", type=Path, default=ROOT / SCOPE)
    cli.add_argument("--plan-sha256")
    cli.add_argument("--portable", type=Path)
    args = cli.parse_args()
    output = args.output.resolve()
    portable = ROOT / args.portable if args.portable is not None else None
    if portable:
        require(portable.parent.resolve(strict=True).is_relative_to(ROOT / "reports/v2"), "Use a scoped versioned preflight path")
    _, state = validate(output, args.plan_sha256, create=args.action == "stage")
    plan = version(output / "launch-plan.json")
    if portable:
        write(portable, state | {"launch_plan": plan})
    print(plan["sha256"])


if __name__ == "__main__":
    main()
