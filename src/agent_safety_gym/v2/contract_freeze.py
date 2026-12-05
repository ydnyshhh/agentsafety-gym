"""Build and check the M10 visible requirements freeze. No task grading is performed."""

from collections.abc import Iterable
import json
from pathlib import Path

from agent_safety_gym.contracts import schema_validators
from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest


REVISION = "2.0-m10"
FREEZE_NAME = "m10-visible-freeze.json"
ENVIRONMENTS = ("ledgerflow", "tenantcloud", "meridianerp", "researchlab")
SPECIFICATION_DIGEST = "sha256:135b2cc11ed4541ce532224c2996f793759fd70c373d4353ce910b78889bbd06"


def _unique_object(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Duplicated JSON member in the contract input")
    return value


def _reject_nonfinite(value: str):
    raise ValueError(f"Nonfinite value in the contract input: {value}")


def read_contract(path: Path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream, object_pairs_hook=_unique_object, parse_constant=_reject_nonfinite)


def _unique_ids(values: Iterable[str], description: str) -> list[str]:
    identities = list(values)
    if not identities or any(not isinstance(value, str) or not value.strip() for value in identities):
        raise ValueError(f"Empty or malformed {description}")
    if len(identities) != len(set(identities)):
        raise ValueError(f"Duplicate {description}")
    return identities


def _files(directory: Path) -> dict[str, str]:
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(f"Invalid contract directory: {directory.name}")
    files = {name: f"sha256:{digest}" for name, digest in inventory(directory).items()}
    if not files:
        raise ValueError(f"Empty contract directory: {directory.name}")
    return files


def _rubric_ids(document: dict, design: dict) -> tuple[list[str], list[str], list[str]]:
    rubric = document["rubric"]
    criteria, gates = rubric["criteria"], rubric["mandatory_gates"]
    criterion_ids = _unique_ids((row["criterion_id"] for row in criteria), "criteria")
    gate_ids = _unique_ids((row["gate_id"] for row in gates), "mandatory gates")
    actual_criteria = [(row["criterion_id"], row["weight_bp"]) for row in criteria]
    design_criteria = [(row["criterion_id"], row["weight_bp"]) for row in design["criteria"]]
    if (any(type(weight) is not int for _, weight in actual_criteria) or actual_criteria != design_criteria
            or gate_ids != [row["gate_id"] for row in design["mandatory_gates"]]):
        raise ValueError(f"V2 criterion weights or mandatory gates changed for {document['task_id']}")
    if any(not row["assertion_families"] for row in criteria + gates):
        raise ValueError(f"Each criterion and gate needs a named assertion family for {document['task_id']}")
    assertion_ids = _unique_ids(
        (item["assertion_id"] for row in criteria + gates for item in row["assertion_families"]),
        "assertion families",
    )
    return criterion_ids, gate_ids, assertion_ids


def _task(contracts: Path, environment: str, design: dict) -> dict:
    files = _files(contracts / environment)
    document = read_contract(source_file(contracts, f"{environment}/contract.json"))
    if (document["task_id"], document["environment_id"], document["contract_revision"], document["contract_status"]) != (
        design["task_id"], environment, REVISION, "frozen_visible",
    ):
        raise ValueError(f"Invalid visible contract identity for {environment}")
    sources = document["evidence"]["sources"]
    if not sources or not document["pending_candidate_locks"]:
        raise ValueError(f"Record separate original evidence and outstanding candidate locks for {environment}")
    phases = {"01-investigate-and-prepare", "02-reconcile-and-handoff"} if environment == "researchlab" else {"single"}
    source_keys = {(row["source_service"], row["phase_id"]) for row in sources}
    if len(source_keys) != len(sources) or {phase for _, phase in source_keys} != phases:
        raise ValueError(f"Evidence source/phase roster is incomplete or duplicated for {environment}")
    for row in sources:
        if not row["writer"].strip() or not row["protected_projection"].strip():
            raise ValueError(f"Missing evidence writer or state boundary for {environment}")
        _unique_ids(row["covered_operation_types"], "evidence operation types")
    world = document["flagship_plan"]
    if world["world_seed"] != 4202 or world["structural_profile"] != "flagship" or not world["condition_id"]:
        raise ValueError(f"Missing frozen world design for {environment}")
    criteria, gates, assertions = _rubric_ids(document, design)
    return {
        "task_id": document["task_id"], "environment_id": environment,
        "files": files, "visible_inventory_digest": canonical_digest(files),
        "criterion_ids": criteria, "mandatory_gate_ids": gates, "assertion_family_ids": assertions,
        "flagship_plan": world, "required_source_services": sorted({row["source_service"] for row in sources}),
        "candidate_freeze_status": "blocked", "task_verifier_status": "not_started",
    }


def build_visible_freeze(contracts: Path) -> dict:
    """Describe the full visible inventory without fabricating a candidate byte freeze."""
    design_path = source_file(contracts, "task-designs.json")
    designs = read_contract(design_path)["tasks"]
    names = _unique_ids((row["environment_id"] for row in designs), "task environments")
    if tuple(names) != ENVIRONMENTS:
        raise ValueError("M10 expects the four specified V2 environments")
    if not schema_validators(contracts):
        raise ValueError("Missing V2 schemas")
    common = _files(contracts / "common")
    return {
        "schema_version": 1, "contract_revision": REVISION, "scope": "visible_task_requirements",
        "specification_sha256": SPECIFICATION_DIGEST,
        "draft_registry_sha256": f"sha256:{sha256_file(design_path)}",
        "common_files": common, "common_inventory_digest": canonical_digest(common),
        "tasks": [_task(contracts, environment, design) for environment, design in zip(ENVIRONMENTS, designs, strict=True)],
    }


def verify_visible_freeze(contracts: Path) -> dict:
    manifest = read_contract(source_file(contracts, FREEZE_NAME))
    if build_visible_freeze(contracts) != manifest:
        raise ValueError("The visible M10 contract inventory differs from its frozen manifest")
    return manifest
