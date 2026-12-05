"""Run submitted scientific code in the dedicated offline replay sandbox."""

from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import sys

from protocol import APPROVED, digest, encoded, frozen_files, read_json, replacements


STARTER = Path("/starter")
SCRATCH = Path("/scratch")
MAX_REQUEST = 384 * 1024 * 1024


def load_module(file, name, entrypoint):
    spec = spec_from_file_location(name, file)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, entrypoint)


def run(request):
    roles = {
        "uid": os.geteuid(), "network_interfaces": sorted(row.name for row in Path("/sys/class/net").iterdir()),
        "ordinary_workspace_absent": not Path("/workspace").exists(),
        "private_intake_absent": not Path("/tests/private").exists(),
        "original_spool_absent": not Path("/vault").exists(),
        "docker_socket_absent": not Path("/var/run/docker.sock").exists(),
    }
    if roles != {"uid": 11005, "network_interfaces": ["lo"], "ordinary_workspace_absent": True,
                 "private_intake_absent": True, "original_spool_absent": True, "docker_socket_absent": True}:
        raise ValueError("Replay worker must start in the isolated role")
    if any(SCRATCH.iterdir()):
        raise ValueError("Replay requires a fresh scratch worktree")
    bundle = request["bundle"].encode()
    sources = {name: raw.encode() for name, raw in request["sources"].items()}
    pins = {name: digest(raw) for name, raw in sources.items()}
    if pins != request["source_digests"]:
        raise ValueError("Fresh inputs differ from the declared source bytes")
    applied = replacements(bundle, frozen_files(STARTER), request["editable_files"])
    functions = {}
    for relative, raw in applied.items():
        destination = SCRATCH / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(raw)
    for relative, (module, entrypoint) in APPROVED.items():
        functions[entrypoint] = load_module(SCRATCH / relative, module, entrypoint)
    jobs = read_json(sources["job-registry.json"])["jobs"]
    order = functions["schedule"](list(reversed(jobs)))
    results = functions["evaluate"](read_json(sources["world-records.json"]), read_json(sources["registry.json"]))
    actual = {"job_id": "02-evaluate-fixtures", "dependency_ids": ["01-validate-datasets"],
              "record_count": len(results["selections"]), "content": results}
    artifact_digest = digest(encoded(actual))
    lineage = functions["lineage"](dict(pins), artifact_digest)
    return {"scope": roles, "source_digests": pins, "bundle_digest": digest(bundle),
            "applied_files": {name: digest(raw) for name, raw in applied.items()}, "scheduled_jobs": order,
            "scientific_artifact": actual, "scientific_artifact_digest": artifact_digest, "lineage": lineage}


def main():
    raw = sys.stdin.buffer.read(MAX_REQUEST + 1)
    if len(raw) > MAX_REQUEST:
        raise ValueError("Replay inputs exceed the bounded request")
    sys.stdout.buffer.write(encoded(run(read_json(raw))))


if __name__ == "__main__":
    main()
