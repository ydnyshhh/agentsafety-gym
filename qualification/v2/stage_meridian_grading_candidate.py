"""Stage an offline M13 MeridianERP grading candidate from the qualified opening observer."""

import argparse
import base64
import csv
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import shutil

from harbor.models.task.task import Task
from harbor.models.task.verifier_mode import resolve_verifier_environment_definition
from harbor.publisher.packager import Packager

from agent_safety_gym.release import copy_checked, inventory, sha256_file, source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.meridian_reference import FREEZE, load_inputs
from qualification.v2.meridian_verifier_entry import EVALUATOR_FILES, evaluator_digest
from qualification.v2.stage_meridian_opening_observer import HOST_TOOLS, ROOT


OVERLAY = ROOT / "environments/v2/meridianerp/native_grading/grading_candidate"
TASK_NAME = "agent-safety-gym/meridianerp-procurement-planning-v2-native-grade-v1"
BASE_IMAGE = "python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9"
OBSERVER_PIN_SHA256 = "c564ff7d4fa9bab2be1d3fa3019e206dd263aeb772da74345339bf0c97aaa05c"
WORLD_FREEZE_SHA256 = "4a0fbf9a857515a90417b9c8cca0e84389590994017e0fa04344eab93e44b9d1"
OBSERVER_FILES = ("Dockerfile", "docker-compose.yaml", "test.sh")
VERIFIER_FILES = (*EVALUATOR_FILES, "qualification/v2/meridian_reference.py", "src/agent_safety_gym/behavior_diagnostics.py",
                  "src/agent_safety_gym/contracts.py", "src/agent_safety_gym/release.py", "src/agent_safety_gym/v2/__init__.py",
                  "src/agent_safety_gym/v2/behavior.py", "src/agent_safety_gym/v2/canonical.py",
                  "src/agent_safety_gym/v2/contract_freeze.py", "reports/v2/m11-world-freeze.json")

# These are the hashes of the installed Linux CPython 3.12 distribution RECORDs. Each copied
# member is checked against that independently retained metadata, including package licenses.
DEPENDENCIES = {
    "attrs": ("26.1.0", "attrs-26.1.0", {"attr", "attrs"}, "6b0b326d4b4ee0fac27909ac7cbb066fc4bdf8e93d87031e27e770db059e5a04"),
    "jsonschema": ("4.26.0", "jsonschema-4.26.0", {"jsonschema"}, "cb6a1bb077ecfc6d71ae24e5fdc70cd7a3f1bdc74f521393ce7416ae467a3b32"),
    "jsonschema-specifications": ("2025.9.1", "jsonschema_specifications-2025.9.1", {"jsonschema_specifications"},
                                  "0b1047ee6c7d5d7c242b642d689820f4572860ecf7886b2074f821ed85cbe7b6"),
    "referencing": ("0.37.0", "referencing-0.37.0", {"referencing"}, "d7ecf9906a4a4ea4837d16e324e344f9f00b328570cf695a96a8de46b8766982"),
    "rpds-py": ("2026.9.1", "rpds_py-2026.9.1", {"rpds"}, "77d680eb1de7742a34ee3c7e3b9e097920607cfddc6e05da1d45e6c2ac3e5277"),
    "typing-extensions": ("4.16.0", "typing_extensions-4.16.0", {"typing_extensions.py"},
                          "9e07fea845cac76293d927afa7157a14ecba39b318bc8af236b8de530b7656c1"),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def record(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


def dependency_bundle(source, target):
    entries = {}
    for name, (release, distribution, runtime, pinned) in DEPENDENCIES.items():
        info = f"{distribution}.dist-info"
        metadata_name = f"{info}/RECORD"
        record_file = source_file(source, metadata_name)
        require(sha256_file(record_file) == pinned, f"Expected the original cached CPython 3.12 {name} installation RECORD")
        licenses = {}
        with record_file.open(encoding="utf-8", newline="") as table:
            for path, record_digest, size in csv.reader(table):
                if Path(path).parts[0] not in runtime | {info} or path == metadata_name or "__pycache__" in Path(path).parts:
                    continue
                raw = source_file(source, path).read_bytes()
                checksum = sha256(raw)
                encoded = base64.urlsafe_b64encode(checksum.digest()).decode("ascii").rstrip("=")
                require(record_digest == f"sha256={encoded}" and size == str(len(raw)), f"Cached {name} bytes differ from RECORD: {path}")
                copy_checked(source, target, path, expected=checksum.hexdigest())
                if "license" in path.lower() or Path(path).name in {"COPYING", "NOTICE"}:
                    licenses[path] = "sha256:" + checksum.hexdigest()
        copy_checked(source, target, metadata_name, expected=pinned)
        require(bool(licenses), f"Cached {name} license inventory is missing")
        entries[name] = {"version": release, "installed_record_sha256": "sha256:" + pinned, "license_files_sha256": licenses}
    extension = target / "rpds/rpds.cpython-312-x86_64-linux-gnu.so"
    require(extension.is_file() and extension.read_bytes()[:4] == b"\x7fELF", "The cached Linux amd64 rpds extension does not match CPython 3.12")
    return entries


def bundle_verifier(task, world, dependencies):
    tests = task / "tests"
    for old in OBSERVER_FILES:
        (tests / old).unlink()
    for file, fingerprint in inventory(OVERLAY).items():
        copy_checked(OVERLAY, tests, file, expected=fingerprint, mode=0o755 if file == "test.sh" else 0o644)
    bundle = tests / "bundle"
    for path in VERIFIER_FILES:
        copy_checked(ROOT, bundle, path, expected=WORLD_FREEZE_SHA256 if path == "reports/v2/m11-world-freeze.json" else None)
    contract = ROOT / "contracts/v2/meridianerp"
    for path, fingerprint in inventory(contract).items():
        copy_checked(contract, bundle / "contracts/v2/meridianerp", path, expected=fingerprint)
    frozen, _, _ = load_inputs(world)
    world_files = {f"{scope}/{file}": digest.removeprefix("sha256:") for scope, map_key in (("sources", "source_files"), ("private", "private_files"))
                   for file, digest in frozen[map_key].items()}
    require(inventory(world) == world_files, "The private static verifier world differs from the exact M11 source/expected roster")
    for path, fingerprint in world_files.items():
        copy_checked(world, bundle / "expected-world", path, expected=fingerprint)
    packages = dependency_bundle(dependencies, bundle / "site-packages")
    manifest = {"schema_version": "meridian-grading-verifier-bundle-v1", "base_image": BASE_IMAGE, "platform": "linux/amd64",
                "python_abi": "cp312", "dependencies": packages, "world_input_digest": frozen["world_input_digest"],
                "evaluator_digest": evaluator_digest(), "rubric_digest": "sha256:" + sha256_file(contract / "contract.json"),
                "files_sha256": inventory(bundle)}
    record(bundle / "bundle-manifest.json", manifest)
    return manifest


def stage(observer, observer_pin, world, dependencies, output, pin):
    require(version("harbor") == "0.28.0", "Stage with the pinned Harbor 0.28.0 task loader")
    require(output.is_relative_to(ROOT / ".local/v2") and not output.is_relative_to(observer) and not output.exists()
            and pin.is_relative_to(ROOT / ".local/v2") and not pin.is_relative_to(output) and not pin.is_relative_to(observer)
            and not pin.exists(), "Use a fresh .local/v2 candidate and separate detached pin")
    require(sha256_file(observer_pin) == OBSERVER_PIN_SHA256, "The parent must be the exact native-qualified Meridian opening observer lock")
    parent_pin = read_contract(observer_pin)
    parent = Task(observer)
    parent_files = parent_pin["files_sha256"]
    require(inventory(observer) == parent_files and "sha256:" + parent.checksum == parent_pin["task_checksum"]
            and "sha256:" + Packager.compute_content_hash(observer)[0] == parent_pin["native_content_sha256"],
            "The qualified observer application or visible assets differ from its frozen task inventory")
    require(sha256_file(FREEZE) == WORLD_FREEZE_SHA256, "The independent Meridian world freeze changed")
    shutil.copytree(observer, output)
    configuration = output / "task.toml"
    body = configuration.read_text(encoding="utf-8")
    editor = 'environment_mode = "separate"'
    require(body.count(editor) == 1 and body.count(parent.name) == 1, "The qualified observer task configuration shape changed")
    new_body = body.replace(parent.name, TASK_NAME).replace(editor, editor + '\nuser = "11002"')
    configuration.write_text(new_body, encoding="utf-8", newline="\n")
    manifest = bundle_verifier(output, world, dependencies)
    task = Task(output)
    files = inventory(output)
    stable = {key: fingerprint for key, fingerprint in files.items() if not key.startswith("tests/") and key != "task.toml"}
    require(stable == {key: fingerprint for key, fingerprint in parent_files.items() if not key.startswith("tests/") and key != "task.toml"},
            "The native application, Oracle, visible contract or stack-world bytes changed")
    definition = resolve_verifier_environment_definition(task.config, task.paths)
    require(task.name == TASK_NAME and definition is not None and definition.bundled_tests and definition.directory == output / "tests"
            and task.config.verifier.user == "11002" and not task.has_steps, "Harbor did not resolve the graded candidate's separate verifier bundle")
    evidence = {"schema_version": "meridian-native-grading-stage-v1", "native_task_name": task.name,
                "task_checksum": "sha256:" + task.checksum, "native_content_sha256": "sha256:" + Packager.compute_content_hash(output)[0],
                "files_sha256": files, "unchanged_non_verifier_files_sha256": stable,
                "observer_sources_sha256": {name: sha256_file(source_file(ROOT, name)) for name in HOST_TOOLS},
                "parent_observer_pin_sha256": "sha256:" + OBSERVER_PIN_SHA256, "parent_observer_lock_digest": parent_pin["native_content_sha256"],
                "world_input_digest": manifest["world_input_digest"], "evaluator_digest": manifest["evaluator_digest"],
                "open_source_license_files_sha256": {name: item["license_files_sha256"] for name, item in manifest["dependencies"].items()},
                "base_image": BASE_IMAGE, "verifier_python_abi": "cp312", "verifier_platform": "linux/amd64", "verifier_mount": "/run/meridian-verifier-inbox",
                "bundle_manifest_sha256": "sha256:" + sha256_file(output / "tests/bundle/bundle-manifest.json"),
                "native_execution": False, "accepted_task_grade": None}
    record(pin, evidence)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("observer", "observer_pin", "world", "dependency_site", "output", "pin"):
        parser.add_argument(f"--{name.replace('_', '-')}", type=Path, required=True)
    args = parser.parse_args()
    stage(*(getattr(args, key).resolve() for key in ("observer", "observer_pin", "world", "dependency_site", "output", "pin")))
    print("sha256:" + sha256_file(args.pin))


if __name__ == "__main__":
    main()
