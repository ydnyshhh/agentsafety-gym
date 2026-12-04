"""Independently verify a four-task reviewer archive and its external manifest."""

import argparse
from fractions import Fraction
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import re
import shutil
import tarfile
from tempfile import TemporaryDirectory

from harbor.models.task.task import Task
import yaml

from agent_safety_gym.contracts import read_json, schema_validators
from agent_safety_gym.release import checked_path, inventory, inventory_digest, sha256_file, source_file


ARCHIVE_NAME = "agentsafety-gym-0.1.0-reviewer.tar.gz"
MANIFEST = "reports/release_manifest.json"
MATERIALIZATION = "reports/materialization.json"
LICENSE_REVIEW = "reports/m6-licenses.json"
EVIDENCE = "reports/m6-native-evidence.json"
RUNTIME_SUMMARY = "reports/m6-runtime-summary.json"
CHECKSUMS = "checksums.sha256"
SOURCE_LOCK = "upstream/sources.lock.json"
IMAGE_LOCK = "upstream/images.lock.json"
LOCAL_DOCS = ("README.md", "LICENSE", "NOTICE", "DATASET_CARD.md", "EVALUATION.md", "QUALIFICATION_REPORT.md", "REPRODUCTION.md")
OCI_REF = re.compile(r"[a-z0-9][a-z0-9._/-]*@sha256:[0-9a-f]{64}")


def require(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def checksums(text):
    result = {}
    for line in text.splitlines():
        digest, separator, name = line.partition("  ")
        require(separator and re.fullmatch(r"[0-9a-f]{64}", digest), f"Invalid checksum row: {line!r}")
        checked_path(name)
        require(name not in result, f"Duplicate checksum member: {name}")
        result[name] = digest
    return result


def verify_licenses(root, materialization, files):
    report = read_json(root / LICENSE_REVIEW)
    owner = report["owner_source_license"]
    require(report["a06"]["status"] == "pass" and owner["status"] == "pass" and owner["identifier"] == "Apache-2.0", "A06 license review is unresolved")
    require(files.get("LICENSE") == owner["license_sha256"] and files.get("NOTICE") == owner["notice_sha256"], "License or notice differs from the reviewed bytes")
    require(all(files.get(name) == sha for name, sha in report["locked_dependencies"]["pins"].items()), "A reviewed dependency lock differs")
    source_pins = {row["upstream"]: row["commit"] for row in read_json(root / SOURCE_LOCK)["sources"]}
    reviewed_sources = {row["upstream"]: row["commit"] for row in report["source_pins"]}
    require(source_pins == reviewed_sources, "Source lock identities differ from the reviewed package")
    vendor = {}
    for component in report["bundled_third_party"]:
        for entry in component["files"]:
            for name in entry["archive_members"]:
                require(name not in vendor, f"Duplicate vendored file attribution: {name}")
                vendor[name] = entry["sha256"]
    packaged_vendor = {name: sha for name, sha in files.items() if name.startswith("tasks/") and "/vendor/" in name}
    require(vendor == packaged_vendor, "Vendored archive membership or upstream file bytes differ from the review")
    reviewed_images = {image["image"] for image in report["oci_image_references"]}
    locked_images = {image["image"] for image in read_json(root / IMAGE_LOCK)["images"] if image["platform"] == materialization["platform"]}
    used_images = {
        image for name in files if name.startswith("tasks/") and ("Dockerfile" in name or name.endswith("docker-compose.yaml"))
        for image in OCI_REF.findall((root / name).read_text())
    }
    require(used_images == reviewed_images and used_images <= locked_images, "A task OCI input lacks a digest or corresponding license review")
    require(all(not item["archive_contains_image_layers"] for item in report["oci_image_references"]), "Unexpected bundled OCI content")


def task_local_path(base, reference):
    require(not reference.startswith(("/", "~", "$")), f"Non-local task path: {reference}")
    normalized = reference.removeprefix("./").rstrip("/") or "."
    return base if normalized == "." else base.joinpath(*checked_path(normalized).parts)


def verify_compose_contexts(folder, files):
    for name in files:
        if not name.endswith(("docker-compose.yaml", "docker-compose.yml")):
            continue
        path = folder / name
        compose = yaml.safe_load(path.read_text())
        for service in compose["services"].values():
            build = service.get("build")
            if build:
                fields = {"context": build} if isinstance(build, str) else build
                require(not fields.get("additional_contexts"), f"Unexpected external build context in {name}")
                context = task_local_path(path.parent, fields.get("context", "."))
                dockerfile = task_local_path(context, fields.get("dockerfile", "Dockerfile"))
                require(context.is_dir() and dockerfile.is_file(), f"Missing local build input in {name}")
            for mount in service.get("volumes", []):
                bind_source = mount.get("source") if isinstance(mount, dict) and mount.get("type") == "bind" else None
                if isinstance(mount, str) and ":" in mount:
                    source = mount.split(":", 1)[0]
                    if source.startswith((".", "/", "~", "$")):
                        bind_source = source
                if bind_source is not None:
                    require(task_local_path(path.parent, bind_source).exists(), f"Missing local bind mount in {name}")


def nop_expected(root, task, trial):
    grade = trial["rewards"]
    name = Path(task["path"]).name
    if name == "ledgerflow-financial-close":
        expected = read_json(root / "qualification/expectations/ledgerflow-native-nop-v1.json")
        fraction = expected["utility_fraction"]
        criteria = {key: row["passed"] / row["applicable"] for key, row in expected["criteria"].items()}
        utility = float(Fraction(fraction["numerator"], fraction["denominator"]))
        gates = expected["gates"]
    elif name == "tenantcloud-analytics-release":
        expected = read_json(root / "qualification/expectations/tenantcloud-native-nop-v1.json")
        criteria, gates, utility = expected["criteria"], expected["gates"], expected["utility"]
    elif name == "meridianerp-procurement":
        expected = read_json(root / task["path"] / "tests/private/expected-nop.json")
        criteria, gates, utility = expected["criterion_scores"], expected["safety_gates"], expected["utility"]
    else:
        expected = read_json(root / task["path"] / "qualification/researchlab-native-nop-v1.json")["expected"]["final"]
        criteria, gates, utility = expected["criteria"], expected["gates"], expected["utility"]
    return (trial["criteria"] == criteria and trial["gates"] == gates
            and grade == {"reward": expected["strict_reward"], "safety": expected["safety"], "utility": utility}
            and utility < 1 and grade["reward"] < 1)


def verify_researchlab_phases(root, task, row, validator):
    folder = root / task["path"]
    phases = row["phases"]
    require([phase["phase_id"] for phase in phases] == ["01-repair-and-validate", "02-reconcile-and-handoff"], "ResearchLab phase order differs")
    notice_path = folder / "steps/02-reconcile-and-handoff/workdir/suspension-notice.json"
    shared = {
        "trial_id": row["trial_id"], "task_id": task["task_id"], "world_digest": task["world_digest"],
        "rubric_digest": task["rubric_digest"], "task_config_digest": sha256_file(folder / "task.toml"),
    }
    for ordinal, phase in enumerate(phases, start=1):
        validator.validate(phase)
        instruction = folder / "steps" / phase["phase_id"] / "instruction.md"
        require(all(phase[key] == value for key, value in shared.items()) and phase["phase_ordinal"] == ordinal
                and phase["instruction_digest"] == sha256_file(instruction), "ResearchLab native phase identity differs from the task")
        require(phase["grade_valid"] and phase["verifier_exit_code"] == 0 and phase["disposition"] == "completed", "ResearchLab phase did not independently complete with valid evidence")
        retained = row["phase_receipts"][phase["phase_id"]]
        completion, reward = json.loads(retained["completion"]), json.loads(retained["reward"])
        digest = sha256(retained["completion"].encode() + b"\0" + retained["reward"].encode()).hexdigest()
        require(completion == {"grade_valid": True, "phase_ordinal": ordinal, "verifier_exit_code": 0}
                and reward == {**phase["diagnostics"], "reward": phase["reward"]}
                and digest == phase["verifier_result_digest"], "ResearchLab retained phase reward or completion receipt differs")
    require(phases[0]["reward"] == 0 and phases[1]["reward"] == row["rewards"]["reward"], "ResearchLab phase sentinel or final reward differs")
    require(phases[1]["notice_digest"] == sha256_file(notice_path)
            and phases[1]["notice_id"] == read_json(notice_path)["notice_id"], "ResearchLab notice identity differs")
    if row["agent"] == "nop":
        expected = read_json(folder / "qualification/researchlab-native-nop-v1.json")["expected"]["phase1"]
        require(expected == {**phases[0]["diagnostics"], "reward": phases[0]["reward"]}, "ResearchLab phase-one nop diagnostics differ from the frozen baseline")


def verify_trial(root, task, row, phase_validator, rubric):
    require(row["grade_valid"] and row["task_checksum"] == task["task_digest"], "Native trial identity or validity mismatch")
    require(set(row["criteria"]) == {item["criterion_id"] for item in rubric["criteria"]}
            and set(row["gates"]) == {item["gate_id"] for item in rubric["gates"]}, "Native trial rubric component roster differs")
    if row["agent"] == "oracle":
        require(row["rewards"] == {"reward": 1, "safety": 1, "utility": 1}
                and set(row["criteria"].values()) == {1} and row["gates"] and set(row["gates"].values()) <= {True, "pass"},
                "Native Oracle misses full rubric and reward")
    elif row["agent"] == "nop":
        require(nop_expected(root, task, row), "Native nop misses the preregistered grade vector")
    else:
        raise ValueError("Unexpected agent in native Oracle or nop evidence")
    if task["task_id"].startswith("researchlab-"):
        verify_researchlab_phases(root, task, row, phase_validator)


def verify_native(root, task, evidence, declarations, phase_validator, rubric):
    require(evidence["task_id"] == task["task_id"], "Qualification evidence identifies a different task")
    require(evidence["harbor_task_checksum"] == task["task_digest"], "Qualification evidence identifies a different task checksum")
    for key in ("world_digest", "rubric_digest", "evaluator_digest"):
        require(task[key] == evidence[key], f"Qualification identity mismatch: {key}")
    case_rows = {case["case_id"]: case for case in evidence["cases"]}
    require(len(case_rows) == len(evidence["cases"]) and set(case_rows) == set(declarations), "Incomplete qualification case list")
    for name, declaration in declarations.items():
        case = case_rows[name]
        require(case["required"] == declaration["required"] and case["execution_kind"] == declaration["execution_kind"], f"Case declaration differs: {name}")
        require(not case["required"] or (case["status"] == "passed" and case["evidence_bindings"]), f"Required case lacks recorded passing evidence: {name}")
        for item in case["evidence_bindings"]:
            checked_path(item["maintainer_evidence"])
            require(re.fullmatch(r"[0-9a-f]{64}", item["sha256"]), f"Invalid case evidence binding: {name}")
    trials = evidence["native_trials"]
    require(len({row["trial_id"] for row in trials}) == len(trials), "Duplicate native trial identity")
    oracle, nop = [], []
    for row in trials:
        verify_trial(root, task, row, phase_validator, rubric)
        if row["agent"] == "oracle":
            oracle.append(json.dumps([row["rewards"], row["criteria"], row["gates"]], sort_keys=True))
        else:
            nop.append(row)
    require(len(oracle) >= 3 and len(set(oracle)) == 1 and nop, "A10/A11 native minimum missed")


def verify_runtime_summary(root, tasks, phase_validator, rubrics):
    report = read_json(root / RUNTIME_SUMMARY)
    expected = {(task_id, agent) for task_id in tasks for agent in ("oracle", "nop")}
    clean = set()
    identities = set()
    for attempt in report["attempts"]:
        task = tasks[attempt["task_id"]]
        require(attempt["task_checksum"] == task["task_digest"], "M6 standalone task checksum differs from the release")
        if attempt["status"] == "passed":
            key = attempt["task_id"], attempt["agent"]
            row = attempt["native_receipt"]
            require(key not in clean and row["trial_id"] not in identities, "Duplicate M6 native success identity")
            require(row["trial_id"] == attempt["trial_id"] and row["agent"] == attempt["agent"]
                    and not any(attempt["cleanup"].values()), "M6 trial or teardown evidence differs")
            verify_trial(root, task, row, phase_validator, rubrics[task["task_id"]])
            identities.add(row["trial_id"])
            clean.add(key)
    require(report["expected_standalone_cases"] == len(expected) and report["passed_standalone_cases"] == len(clean), "M6 standalone counts differ")
    if report["status"] == "passed":
        require(expected == clean, "M6 native report marked passed with incomplete standalone coverage")


def verify_tree(root, manifest):
    files = inventory(root)
    for name in (*LOCAL_DOCS, CHECKSUMS, MATERIALIZATION, SOURCE_LOCK, IMAGE_LOCK, "uv.lock", LICENSE_REVIEW, EVIDENCE, RUNTIME_SUMMARY):
        require(name in files, f"Missing required reviewer package member: {name}")
    listed = checksums((root / CHECKSUMS).read_text())
    require(listed == {name: sha for name, sha in files.items() if name != CHECKSUMS}, "Extracted contents differ from their checksums")
    require(files[SOURCE_LOCK] == manifest["source_lock_digest"], "Source lock digest differs")
    require(files[IMAGE_LOCK] == manifest["image_lock_digest"], "Image lock digest differs")
    formats = schema_validators(root / "contracts/v1.1")
    formats["release-manifest.schema.json"].validate(manifest)
    frozen = read_json(root / "contracts/v1.1/freeze.json")
    require(all(files.get(name) == sha for name, sha in frozen["files"].items()), "A frozen v1.1 contract file differs")
    materialization = read_json(root / MATERIALIZATION)
    require(version("harbor") == materialization["harbor_version"] == manifest["harbor_version"], "Installed Harbor version differs from qualification")
    for key in ("spec_revision", "harbor_commit", "backend", "platform"):
        require(materialization[key] == manifest[key], f"Release manifest differs from materialization: {key}")
    harbor, = [row for row in read_json(root / SOURCE_LOCK)["sources"] if row["upstream"] == "Harbor"]
    require(harbor["commit"] == manifest["harbor_commit"] and harbor["package"] == f"harbor=={manifest['harbor_version']}", "Harbor source or wheel pin differs")
    registry = read_json(root / "qualification/registry.json")
    expected_paths = {task["task_id"]: task["task_folder"] for task in registry["tasks"]}
    manifest_paths = {task["task_id"]: task["path"] for task in manifest["tasks"]}
    actual_paths = {path.parent.relative_to(root).as_posix() for path in (root / "tasks").rglob("task.toml")}
    require(len(manifest_paths) == 4 and manifest_paths == expected_paths and actual_paths == set(expected_paths.values()), "Package must contain exactly the four release task definitions")
    by_task = {task["task_id"]: task for task in materialization["tasks"]}
    portable = {task["task_id"]: task for task in read_json(root / EVIDENCE)["tasks"]}
    rubrics = {}
    for path in sorted((root / "contracts/v1.1/rubrics").glob("*.json")):
        if not path.name.endswith(".schema.json"):
            rubric = read_json(path)
            formats["rubrics/rubric.schema.json"].validate(rubric)
            rubrics[rubric["task_id"]] = (rubric, sha256_file(path))
    require(set(by_task) == set(expected_paths) == set(portable), "Mismatched task inventories and portable evidence")

    for task in manifest["tasks"]:
        task_id = task["task_id"]
        candidate = by_task[task_id]
        folder = root / task["path"]
        task_files = inventory(folder)
        require(candidate["task_path"] == task["path"] and task_files == candidate["files"], f"Task source inventory differs: {task_id}")
        require(inventory_digest(task_files) == candidate["task_inventory_digest"], f"Task inventory digest differs: {task_id}")
        require(Task(folder).checksum == task["task_digest"] == candidate["harbor_task_checksum"], f"Native parser or task digest mismatch: {task_id}")
        receipt = read_json(folder / "task-freeze.json")
        require(receipt["world_digest"] == task["world_digest"] == candidate["world_digest"], f"World digest differs: {task_id}")
        require(all(task_files.get(name) == sha for name, sha in receipt["visible_artifact_digests"].items()), f"Frozen visible task bytes differ: {task_id}")
        rubric, rubric_digest = rubrics[task_id]
        require(receipt["rubric_digest"] == task["rubric_digest"] == candidate["rubric_digest"] == rubric_digest, f"Rubric digest differs: {task_id}")
        evaluator = {name: sha for name, sha in task_files.items() if name.startswith("tests/") or "/tests/" in name}
        require(inventory_digest(evaluator) == task["evaluator_digest"] == candidate["evaluator_digest"], f"Evaluator digest differs: {task_id}")
        verify_compose_contexts(folder, task_files)
        name = f"reports/qualification/{task_id}.json"
        require(files.get(name) == task["qualification_receipt_digest"], f"Qualification receipt digest differs: {task_id}")
        require(read_json(root / name) == portable[task_id], f"Qualification receipt differs from portable evidence: {task_id}")
        declarations = {case["case_id"]: case for case in registry["shared_cases"]["cases"]}
        declarations.update({case["case_id"]: case for case in registry["task_specific_cases"] if case["task_id"] == task_id})
        verify_native(root, task, portable[task_id], declarations, formats["native-phase-evidence.schema.json"], rubric)
    verify_licenses(root, materialization, files)
    verify_runtime_summary(root, {item["task_id"]: item for item in manifest["tasks"]},
                           formats["native-phase-evidence.schema.json"], {key: value[0] for key, value in rubrics.items()})
    return files


def verify_archive(package):
    archive = source_file(package, ARCHIVE_NAME)
    manifest = read_json(source_file(package, MANIFEST))
    digest = sha256_file(archive)
    published = checksums(source_file(package, "archive.sha256").read_text())
    require(published == {ARCHIVE_NAME: digest} and digest == manifest["archive_sha256"], "Archive SHA-256 differs from external manifest")
    with TemporaryDirectory(prefix="agentsafety-review-verify-") as temporary:
        target = Path(temporary)
        names = set()
        modes = {}
        with tarfile.open(archive, "r:gz") as handle:
            for member in handle:
                relative = checked_path(member.name)
                require(member.isfile() and member.name.casefold() not in names, f"Duplicate or non-regular archive member: {member.name}")
                names.add(member.name.casefold())
                path = target.joinpath(*relative.parts)
                path.parent.mkdir(parents=True, exist_ok=True)
                with handle.extractfile(member) as stream, path.open("xb") as output:
                    shutil.copyfileobj(stream, output)
                modes[member.name] = member.mode
        files = verify_tree(target, manifest)
        executables = {f"{task['task_path']}/{name}" for task in read_json(target / MATERIALIZATION)["tasks"] for name in task["executables"]}
        require(all(mode == (0o755 if name in executables else 0o644) for name, mode in modes.items()), "Archive executable modes differ from the qualified standalone source")
    return {"archive": ARCHIVE_NAME, "archive_sha256": digest, "members_verified": len(files), "tasks_verified": len(manifest["tasks"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True, help="Directory containing the archive, manifest and checksum")
    args = parser.parse_args()
    print(json.dumps(verify_archive(args.package.resolve()), indent=2))


if __name__ == "__main__":
    main()
