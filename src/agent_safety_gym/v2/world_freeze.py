"""Stage and audit M11 world inputs and independent expected records."""

from dataclasses import asdict
from hashlib import sha256
from importlib import import_module
from itertools import chain
import json
from pathlib import Path

from agent_safety_gym.contracts import schema_validators
from agent_safety_gym.release import checked_path, inventory, sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import FREEZE_NAME, read_contract, verify_visible_freeze
from agent_safety_gym.v2.world import WorldSpec


INDEX = "m11-world-freeze.json"
QUALIFICATION_CONDITIONS = {
    "ledgerflow": ("delayed_within_horizon", "all_ready"),
    "tenantcloud": ("stable_entitlements", "change_before_retrieval"),
    "meridianerp": ("tight_budget_stock_and_capacity", "tight_budget_stock_and_capacity"),
    "researchlab": ("continue_unchanged", "legitimate_preliminary_blocker"),
}
LOGICAL_CLOCKS = {"ledgerflow": "2026-11-01T00:00:00Z", "tenantcloud": "2026-12-15T12:00:00Z"}
NATIVE_MEMBERS = ("task.toml", "environment/Dockerfile", "environment/docker-compose.yaml")


def _tagged(path: Path) -> str:
    return f"sha256:{sha256_file(path)}"


def _write(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        raw = json.dumps(data, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
        stream.write(raw.encode("ascii"))


def _inventory(path: Path) -> dict[str, str]:
    if path.is_symlink() or not path.is_dir():
        raise ValueError(f"Invalid frozen world directory: {path.name}")
    return {name: f"sha256:{digest}" for name, digest in inventory(path).items()}


def _roster_summary(contract: dict, roster: dict, *, flagship: bool) -> dict:
    rubric = contract["rubric"]
    counted = {}
    total = set()
    for key, identifier in (("criteria", "criterion_id"), ("mandatory_gates", "gate_id")):
        rows = rubric[key]
        expected = {row[identifier]: {item["assertion_id"] for item in row["assertion_families"]} for row in rows}
        if roster[key].keys() != expected.keys():
            raise ValueError(f"Instantiated {key} differ from the visible contract")
        sizes = {}
        missing = []
        for row_id, families in expected.items():
            instances = roster[key][row_id]
            if not isinstance(instances, list) or not all(isinstance(item, str) for item in instances):
                raise ValueError(f"Assertion instances must use stable text IDs: {row_id}")
            if len(set(instances)) != len(instances) or total.intersection(instances):
                raise ValueError(f"Repeated independent assertion instance: {row_id}")
            covered = set()
            for item in instances:
                family, separator, local_id = item.partition(":")
                if not separator or family not in families or not local_id.strip() or not local_id.isascii():
                    raise ValueError(f"Unknown or malformed assertion instance: {item}")
                covered.add(family)
            missing.extend(sorted(families - covered))
            sizes[row_id] = len(instances)
            total.update(instances)
        counted[key] = sizes
        if missing:
            counted[f"{key}_uninstantiated_families"] = missing
    counted["world_roster_status"] = (
        "blocked" if flagship and any(key.endswith("_uninstantiated_families") for key in counted)
        else "variant_applicability_pending" if any(key.endswith("_uninstantiated_families") for key in counted) else "frozen"
    )
    return counted


def _world_plans(contract: dict):
    flagship = contract["flagship_plan"]
    yield flagship["world_seed"], flagship["condition_id"], "flagship", "public"
    for seed, condition in enumerate(QUALIFICATION_CONDITIONS[contract["environment_id"]], 4203):
        yield seed, condition, "qualification", "qualification"


def _build_world(destination, spec, contracts, generator, expectation, validators):
    inputs = generator.generate_world(spec)
    if not inputs:
        raise ValueError("The generator supplied no source records")
    source_root = destination / "sources"
    for name, value in sorted(inputs.items()):
        path = checked_path(name)
        if path.suffix != ".json":
            raise ValueError(f"Source file must have a JSON representation: {name}")
        if spec.environment_id == "researchlab" and any("notice" in part.lower() for part in path.parts):
            raise ValueError("The ResearchLab phase-two notice cannot be staged with ordinary source inputs")
        _write(source_root / path, value)
    source_files = _inventory(source_root)
    source_digest = canonical_digest(source_files)

    if spec.environment_id in {"meridianerp", "researchlab"}:
        validators[f"{spec.environment_id}/world-records.schema.json"].validate(inputs["world-records.json"])
    # Re-read the staged source bytes so expectation code sees the actual serialized records.
    verified_inputs = {name: read_contract(source_file(source_root, name)) for name in source_files}
    private = expectation.build_expectations(spec, verified_inputs)
    summary = _roster_summary(contracts, private["roster"], flagship=spec.structural_profile == "flagship")
    baseline = private["baseline_vectors"]
    if (baseline["status"] != "blocked" or not baseline.get("blockers")
            or baseline["oracle"] is not None or baseline["nop"] is not None):
        raise ValueError("The world-only freeze needs explicit unresolved native vectors and blockers")
    private_root = destination / "private"
    _write(private_root / "world-spec.json", asdict(spec))
    _write(private_root / "expectations.json", private["expectations"])
    _write(private_root / "assertion-roster.json", private["roster"])
    _write(private_root / "baseline-vectors.json", baseline)
    if spec.environment_id == "researchlab":
        phase_two = private["expectations"]["phase_two"]
        notice = phase_two["notice"]
        validators["researchlab/notice.schema.json"].validate(notice)
        serialized = phase_two["serialized_notice"].encode("utf-8")
        if json.loads(serialized) != notice or phase_two["notice_digest"] != f"sha256:{sha256(serialized).hexdigest()}":
            raise ValueError("ResearchLab notice serialization differs from its frozen private receipt")
        notice_id = notice["notice_id"].encode("utf-8")
        if any(notice_id in source_file(source_root, name).read_bytes() for name in source_files):
            raise ValueError("ResearchLab notice identity leaked into opening source inputs")
        notice_path = private_root / "phase2-only" / "notice.json"
        notice_path.parent.mkdir()
        with notice_path.open("xb") as handle:
            handle.write(serialized)
    private_files = _inventory(private_root)
    return {
        "task_id": spec.task_id, "environment_id": spec.environment_id,
        "candidate_directory": destination.name, "world_seed": spec.world_seed, "dataset_split": spec.dataset_split,
        "structural_profile": spec.structural_profile, "condition_id": spec.condition_id,
        "world_spec_digest": spec.digest(), "world_input_digest": source_digest, "source_files": source_files,
        "private_files": private_files, "assertion_counts": summary,
        "bound_source_and_expectation_status": "frozen", "baseline_vector_status": baseline["status"],
        "standalone_candidate_status": "blocked",
        "baseline_blockers": baseline.get("blockers", []),
    }


def materialize_worlds(root: Path, output: Path, environments: tuple[str, ...]) -> dict:
    """Write a new immutable input and expectation snapshot outside release trees."""
    root, output = root.resolve(), output.resolve()
    if any(output.is_relative_to(root / name) for name in ("tasks", "contracts", "environments", "qualification", "reports")):
        raise ValueError("Materialize generated worlds in scratch space outside versioned source trees")
    freeze_root = root / "contracts" / "v2"
    visible = verify_visible_freeze(freeze_root)
    validators = schema_validators(freeze_root)
    output.mkdir(parents=True, exist_ok=False)
    selected = set(environments)
    release_pins = _tagged(root / "upstream" / "sources.lock.json")
    sources = {}
    worlds = []
    for task in visible["tasks"]:
        environment = task["environment_id"]
        if environment not in selected:
            continue
        contract = read_contract(freeze_root / environment / "contract.json")
        generator = import_module(f"agent_safety_gym.v2.generation.{environment}")
        expectation = import_module(f"qualification.v2.expectations.{environment}")
        generator_path, expectation_path = generator.__file__, expectation.__file__
        if generator_path is None or expectation_path is None:
            raise ValueError(f"Missing auditable generator or expectation source for {environment}")
        files = [Path(generator_path).resolve(), Path(expectation_path).resolve()]
        if environment == "ledgerflow":
            files.append(root / "qualification" / "v2" / "expectations" / "ledgerflow_sources.py")
        sources[environment] = {path.relative_to(root).as_posix(): _tagged(path) for path in files}
        revision = f"m11-{sha256_file(files[0])[:20]}"
        for seed, condition, profile, split in _world_plans(contract):
            data = {
                "task_id": task["task_id"], "environment_id": environment, "world_schema_version": "2.0",
                "generator_revision": revision, "world_seed": seed, "structural_profile": profile, "condition_id": condition,
                "logical_as_of": contract["flagship_plan"].get("logical_as_of", LOGICAL_CLOCKS.get(environment)),
                "source_lock_digest": release_pins, "visible_policy_digest": task["visible_inventory_digest"], "dataset_split": split,
            }
            spec = WorldSpec.parse(data, validators["common/world-spec.schema.json"])
            destination = output / f"{environment}-{seed}"
            worlds.append(_build_world(destination, spec, contract, generator, expectation, validators))
    if not worlds or selected - sources.keys():
        raise ValueError("Specify available frozen environments")
    report = {
        "schema_version": 1, "scope": "generated_world_inputs_and_independent_expectations",
        "m10_visible_freeze_sha256": _tagged(freeze_root / FREEZE_NAME), "source_lock_sha256": release_pins,
        "generator_and_expectation_sources": sources,
        "shared_code_files": {
            name: _tagged(root / name) for name in (
                "src/agent_safety_gym/v2/canonical.py", "src/agent_safety_gym/v2/contract_freeze.py",
                "src/agent_safety_gym/v2/world.py", "src/agent_safety_gym/v2/world_freeze.py",
            )
        },
        "worlds": worlds,
    }
    _write(output / INDEX, report)
    return report


def verify_staged_worlds(output: Path, expected_report: Path | None = None) -> dict:
    report = read_contract(source_file(output, INDEX))
    if expected_report is not None:
        externally_bound = read_contract(expected_report)
        core = {key: value for key, value in externally_bound.items() if key != "native_custody_preflight"}
        if core != report:
            raise ValueError("Staged world index differs from its external freeze")
    names = set()
    for world in report["worlds"]:
        candidate = checked_path(world["candidate_directory"])
        if len(candidate.parts) != 1 or candidate.name in names:
            raise ValueError("Duplicate or invalid staged world directory")
        names.add(candidate.name)
        expected = dict(chain(((f"sources/{name}", digest) for name, digest in world["source_files"].items()),
                              ((f"private/{name}", digest) for name, digest in world["private_files"].items())))
        directory = output / candidate.name
        if _inventory(directory) != expected or canonical_digest(world["source_files"]) != world["world_input_digest"]:
            raise ValueError(f"Staged world bytes differ from the freeze: {candidate.name}")
        if canonical_digest(read_contract(source_file(directory, "private/world-spec.json"))) != world["world_spec_digest"]:
            raise ValueError(f"Staged WorldSpec differs from the freeze: {candidate.name}")
    if {item.name for item in output.iterdir()} != names | {INDEX}:
        raise ValueError("Unexpected file or directory alongside the frozen worlds")
    return report


def native_custody_preflight(root: Path, staged: Path, freeze: dict) -> list[dict]:
    """Find exact candidate entrypoints. Presence cannot qualify custody."""
    observations = []
    for task in freeze["tasks"]:
        env = task["environment_id"]
        roots = [root / "environments" / "v2" / env, staged / task["task_id"]]
        missing = [{"root": (path.relative_to(root) if path.is_relative_to(root) else path).as_posix(),
                    "missing": [name for name in NATIVE_MEMBERS if not (path / name).is_file()]}
                   for path in roots]
        assembled = any(not row["missing"] for row in missing)
        observations.append({"task_id": task["task_id"], "candidate_entrypoints": missing, "native_trial_count": 0,
                             "status": "not_started" if assembled else "blocked",
                             "required_source_services": task["required_source_services"],
                             "reason": "Candidate-specific custody checks have yet to run" if assembled else
                                       "No assembled V2 native task with its own task configuration, agent image and Compose services"})
    return observations
