"""Prepare a fresh LedgerFlow application tree for a separate replay worker."""

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from agent_safety_gym.contracts import read_json, schema_validators
from agent_safety_gym.release import checked_path, dump_json, inventory, inventory_digest, source_file


CONTRACTS = Path(__file__).resolve().parents[3] / "contracts/v2/ledgerflow"
TASK = "ledgerflow-close-recovery-v2"
LOCK_SCHEMA = "ledgerflow-editable-baseline-v1"
SHA256 = re.compile(r"sha256:[0-9a-f]{64}")
MAX_BASELINE_LOCK_BYTES = 1024 * 1024


@dataclass(frozen=True)
class Replacement:
    path: str
    base_sha256: str
    replacement_sha256: str
    content: bytes


def tagged(content: bytes) -> str:
    return "sha256:" + sha256(content).hexdigest()


def unique_members(pairs):
    members = {}
    for name, value in pairs:
        if name in members:
            raise ValueError(f"Repeated JSON member: {name}")
        members[name] = value
    return members


def reject_constant(token):
    raise ValueError(f"Invalid JSON numeric constant: {token}")


def bounded_json(path: Path, max_bytes: int):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular JSON file: {path.name}")
    with path.open("rb") as stream:
        raw = stream.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError(f"JSON file exceeds its byte bound: {path.name}")
    document = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_members, parse_constant=reject_constant)
    return raw, document


def baseline_manifest(path: Path, expected_sha256: str) -> dict[str, str]:
    raw, manifest = bounded_json(path, MAX_BASELINE_LOCK_BYTES)
    if tagged(raw) != expected_sha256:
        raise ValueError("The baseline lock differs from the independently pinned digest")
    if (not isinstance(manifest, dict) or manifest.keys() != {"schema_version", "task_id", "files"}
            or manifest["schema_version"] != LOCK_SCHEMA or manifest["task_id"] != TASK
            or not isinstance(manifest["files"], dict) or not manifest["files"]):
        raise ValueError("Invalid LedgerFlow replay baseline lock")
    sources = manifest["files"]
    for name, identity in sources.items():
        checked_path(name)
        if not isinstance(identity, str) or SHA256.fullmatch(identity) is None:
            raise ValueError(f"Invalid baseline digest: {name}")
    return sources


def validate_bundle(path: Path, baseline: dict[str, str], contracts: Path = CONTRACTS):
    contract = read_json(contracts / "contract.json")
    limits = contract["editable_bundle"]
    bundle_spec, = [item for item in contract["submissions"]["required"] if item["path"] == "changes.json"]
    raw, document = bounded_json(path, bundle_spec["max_bytes"])
    if not isinstance(document, dict) or document.keys() != {"contract_id", "changes"}:
        raise ValueError("Expected the frozen LedgerFlow source replacement bundle")
    validator = schema_validators(contracts)["submissions.schema.json"]
    validator.validate(document)
    changes = document["changes"]
    paths = [row["path"] for row in changes]
    if paths != sorted(set(paths)) or len(changes) > limits["max_files"]:
        raise ValueError("Replacement paths must be unique and in canonical order")
    replacements = []
    for row in changes:
        name = row["path"]
        checked_path(name)
        content = row["content"].encode("utf-8")
        if len(content) > limits["max_file_decoded_bytes"]:
            raise ValueError(f"Decoded replacement exceeds its byte bound: {name}")
        if baseline.get(name) != row["base_sha256"]:
            raise ValueError(f"Replacement does not bind an existing independently pinned file: {name}")
        if tagged(content) != row["replacement_sha256"]:
            raise ValueError(f"Replacement digest differs from exact UTF-8 bytes: {name}")
        replacements.append(Replacement(name, row["base_sha256"], row["replacement_sha256"], content))
    if sum(len(item.content) for item in replacements) > limits["max_total_decoded_bytes"]:
        raise ValueError("Decoded replacement bundle exceeds its total byte bound")
    return tagged(raw), replacements


def stage_replay(
    baseline: Path,
    lock: Path,
    lock_sha256: str,
    output: Path,
    changes: Path | None,
    contracts: Path = CONTRACTS,
):
    """Validate the full source lock and publish a source-only replay preparation."""
    pinned = baseline_manifest(lock, lock_sha256)
    if baseline.is_symlink() or not baseline.is_dir():
        raise ValueError("Expected an independently owned regular application directory")
    baseline = baseline.resolve(strict=True)
    output = output.parent.resolve(strict=True) / output.name
    if output == baseline or output.is_relative_to(baseline) or baseline.is_relative_to(output):
        raise ValueError("Replay output must be disjoint from the immutable source directory")
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    baseline_bytes = {name: f"sha256:{identity}" for name, identity in inventory(baseline).items()}
    if baseline_bytes != pinned:
        raise ValueError("Baseline file membership or content differs from the independently pinned lock")
    bundle_digest, replacements = (None, []) if changes is None else validate_bundle(changes, pinned, contracts)
    edited = {item.path: item for item in replacements}
    with TemporaryDirectory(prefix=".ledgerflow-replay-", dir=output.parent) as temporary:
        prepared = Path(temporary) / "prepared"
        destination = prepared / "application"
        destination.mkdir(parents=True)
        for name, expected in sorted(pinned.items()):
            contents = source_file(baseline, name).read_bytes()
            if tagged(contents) != expected:
                raise ValueError(f"Baseline file changed while staging: {name}")
            replacement = edited.get(name)
            target = destination.joinpath(*checked_path(name).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(contents if replacement is None else replacement.content)
            target.chmod(0o644)
        staged = inventory(destination)
        report = {
            "schema_version": "ledgerflow-replay-materialization-v1", "task_id": TASK,
            "status": "source-staged", "native_replay": "pending", "baseline_lock_sha256": lock_sha256,
            "baseline_inventory_sha256": "sha256:" + inventory_digest({key: identity[7:] for key, identity in pinned.items()}),
            "replay_inventory_sha256": "sha256:" + inventory_digest(staged),
            "bundle_sha256": bundle_digest, "bundle_present": changes is not None,
            "replacements": [{"path": item.path, "base_sha256": item.base_sha256,
                              "replacement_sha256": item.replacement_sha256} for item in replacements],
        }
        dump_json(prepared / "materialization.json", report)
        output.mkdir(mode=0o700, exist_ok=False)
        try:
            prepared.rename(output / "replay")
        except OSError:
            output.rmdir()
            raise
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--baseline-lock", type=Path, required=True)
    parser.add_argument("--expected-lock-sha256", required=True)
    parser.add_argument("--changes", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = stage_replay(args.baseline, args.baseline_lock, args.expected_lock_sha256, args.output, args.changes)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
