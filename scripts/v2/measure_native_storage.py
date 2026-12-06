"""Record scoped Docker layer sizes and logical retained artifact bytes."""

import argparse
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import stat
import subprocess

from scripts.audit_m5_runtime import docker
from scripts.v2.measure_native_resources import CONTAINER, PROJECT


LAYER_FIELDS = '|'.join((
    '{{.Id}}',
    '{{index .Config.Labels "com.docker.compose.project"}}',
    '{{index .Config.Labels "com.docker.compose.service"}}',
    '{{json .SizeRw}}',
    '{{json .SizeRootFs}}',
))


def layer_scope(projects):
    containers = {}
    for project in projects:
        label = f"label=com.docker.compose.project={project}"
        for identity in docker("ps", "--all", "--quiet", "--no-trunc", "--filter", label):
            if not CONTAINER.fullmatch(identity) or identity in containers:
                raise ValueError("Docker returned an unexpected or duplicated container identity")
            containers[identity] = project
    return containers


def read_layers(rows, expected):
    layers = {}
    for row in rows:
        identity, project, service, raw_writable, raw_root = row.split("|")
        if identity in layers or expected.get(identity) != project or not service:
            raise ValueError("Docker inspection reported an unexpected container or scope")
        writable, root = json.loads(raw_writable), json.loads(raw_root)
        if any(size is not None and (type(size) is not int or size < 0) for size in (writable, root)):
            raise ValueError("Docker returned an invalid layer size")
        layers[identity] = {"container_id": identity, "project": project, "service": service,
                            "writable_layer_bytes": writable, "root_filesystem_bytes_including_shared_layers": root}
    if layers.keys() != expected.keys():
        raise ValueError("Docker inspection omitted an expected container")
    return sorted(layers.values(), key=lambda row: (row["project"], row["service"], row["container_id"]))


def layer_observation(projects):
    try:
        before = layer_scope(projects)
        if not before:
            return {"status": "no_scoped_containers", "containers": []}
        rows = docker("container", "inspect", "--size", "--format", LAYER_FIELDS, *sorted(before))
        if layer_scope(projects) != before:
            return {"status": "scope_changed_during_inspection", "containers": []}
        return {"status": "observed", "containers": read_layers(rows, before)}
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        return {"status": "inspection_unavailable", "error_type": type(error).__name__, "containers": []}


def artifact_observation(directory):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("Provide an existing regular artifact directory")
    files = 0
    logical_bytes = 0
    excluded = 0
    for root, directories, names in os.walk(directory, followlinks=False, onerror=raise_walk_error):
        for name in directories[:]:
            path = Path(root) / name
            if path.is_symlink():
                directories.remove(name)
                excluded += 1
        for name in names:
            info = (Path(root) / name).lstat()
            if stat.S_ISREG(info.st_mode):
                files += 1
                logical_bytes += info.st_size
            else:
                excluded += 1
    return {"regular_file_count": files, "logical_file_bytes": logical_bytes,
            "excluded_non_regular_entries": excluded}


def raise_walk_error(error):
    raise error


def capture(projects, artifacts, run_id, cache_mode):
    if not projects or len(projects) != len(set(projects)) or not all(PROJECT.fullmatch(name) for name in projects):
        raise ValueError("Use distinct explicitly named local qualification scopes")
    started = datetime.now(UTC)
    layers = layer_observation(projects)
    artifacts = artifact_observation(artifacts)
    return {"schema_version": "native-storage-observation-v1", "run_id": run_id, "projects": sorted(projects),
            "started_at_utc": started.isoformat(), "finished_at_utc": datetime.now(UTC).isoformat(),
            "cache_mode_declared_by_caller": cache_mode, "docker_layer_sizes": layers,
            "retained_artifacts": artifacts, "exclusive_disk_bytes": None,
            "scope": "Docker-reported container layers and logical artifact bytes. Volume occupancy, shared image layers, build cache, and exclusive physical disk are separate measurements."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", action="append", required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--cache-mode", choices=("warm", "cold_build", "cold_empty_engine", "unknown"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.is_symlink() or args.output.exists() or args.output.resolve().is_relative_to(args.artifacts.resolve()):
        parser.error("Use a fresh receipt outside the measured artifact directory")
    report = capture(args.project, args.artifacts, args.run_id, args.cache_mode)
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(report, output, indent=2, sort_keys=True)
        output.write("\n")


if __name__ == "__main__":
    main()
