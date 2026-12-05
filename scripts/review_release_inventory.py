"""Count release task files by source role directly from the reviewer archive."""

import argparse
from collections import Counter
from hashlib import file_digest
import json
from pathlib import Path, PurePosixPath
import tarfile


def source_role(parts):
    if "tests" in parts:
        return "verifier"
    if "solution" in parts:
        return "reference"
    if parts[0] != "environment":
        return "instructions_and_metadata"
    if "fixtures" in parts:
        return "synthetic_inputs"
    if any(role in parts for role in ("contracts", "operations", "schemas")):
        return "visible_contracts"
    if parts[1] in {"application", "ofbiz"}:
        return "application_and_integrations"
    return "service_wiring"


def inventory(path):
    with path.open("rb") as stream:
        archive_sha256 = file_digest(stream, "sha256").hexdigest()
    tasks = {}
    with tarfile.open(path, "r:gz") as archive:
        for member in archive:
            parts = PurePosixPath(member.name).parts
            if member.isfile() and len(parts) >= 3 and parts[0] == "tasks":
                tasks.setdefault(parts[1], Counter())[source_role(parts[2:])] += 1
    return {
        "archive_sha256": archive_sha256,
        "tasks": {task: {"total": counts.total(), "by_role": dict(counts)} for task, counts in tasks.items()},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    print(json.dumps(inventory(parser.parse_args().archive), indent=2, sort_keys=True))
