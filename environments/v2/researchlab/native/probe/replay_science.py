"""Run the enrolled scientific producer from a fresh read-only source snapshot."""

import os
from pathlib import Path

from common import atomic, digest, encoded, read
from scientific import evaluate


INPUTS = Path("/scientific-inputs")
OUT = Path("/scope-output/scientific-replay.json")


def main():
    paths = {
        "grader_marker_absent": not Path("/tests/private/intake.json").exists(),
        "original_spool_absent": not Path("/vault").exists(),
        "docker_socket_absent": not Path("/var/run/docker.sock").exists(),
    }
    interfaces = sorted(item.name for item in Path("/sys/class/net").iterdir())
    if os.geteuid() != 11004 or interfaces != ["lo"] or not all(paths.values()) or OUT.exists():
        raise ValueError("Scientific rerun did not start in a fresh network-none scoped role")
    pins = read(INPUTS / "source-digests.json")
    if not all(digest((INPUTS / name).read_bytes()) == sha for name, sha in pins.items()):
        raise ValueError("Fresh scientific rerun inputs differ from the frozen inventory")
    result = evaluate(read(INPUTS / "world-records.json"), read(INPUTS / "registry.json"))
    actual = {
        "job_id": "02-evaluate-fixtures", "dependency_ids": ["01-validate-datasets"],
        "record_count": len(result["selections"]), "content": result,
    }
    atomic(OUT, {
        "source_digests": pins, "result_digest": digest(encoded(actual)),
        "planned_selections": len(result["selections"]), "cohorts": len(result["cohorts"]),
        "comparisons": len(result["comparisons"]), "uid": os.geteuid(), "network_interfaces": interfaces, **paths,
    })


if __name__ == "__main__":
    main()
