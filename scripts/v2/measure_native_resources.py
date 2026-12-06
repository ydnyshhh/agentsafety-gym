"""Sample concurrent Docker resource use for explicitly named Harbor projects."""

import argparse
from datetime import UTC, datetime
import json
import math
from pathlib import Path
import re
import subprocess
import time

from scripts.audit_m5_runtime import docker, split_io


PROJECT = re.compile(r"(?:ledgerflow|tenantcloud|meridian(?:erp)?|researchlab)[a-z0-9_-]{1,100}"
                     r"|(?:replay-)?task__[a-z0-9]{7}__(?:env|verifier__trial)", re.ASCII)
CONTAINER = re.compile(r"[a-f0-9]{64}", re.ASCII)


def scoped_containers(projects):
    entries = {}
    for project in projects:
        label = f"label=com.docker.compose.project={project}"
        for identity in docker("ps", "--quiet", "--no-trunc", "--filter", label):
            if not CONTAINER.fullmatch(identity) or identity in entries:
                raise ValueError("Docker returned an unexpected or duplicated container identity")
            entries[identity] = project
    return entries


def measurements(rows, expected):
    values = [json.loads(row) for row in rows]
    ids = {row["ID"] for row in values}
    if ids != set(expected) or len(ids) != len(values):
        return None
    samples = []
    for row in values:
        text = row["CPUPerc"]
        if not text.endswith("%"):
            raise ValueError("Docker omitted a container CPU sample")
        cpu = float(text[:-1])
        if not math.isfinite(cpu) or cpu < 0:
            raise ValueError("Docker reported invalid CPU use")
        memory, limit = split_io(row["MemUsage"])
        block_read, block_write = split_io(row["BlockIO"])
        samples.append({"project": expected[row["ID"]], "container": row["Name"], "cpu_percent": cpu,
                        "memory_bytes": memory, "memory_limit_bytes": limit, "block_read_bytes": block_read,
                        "block_write_bytes": block_write})
    return sorted(samples, key=lambda row: (row["project"], row["container"]))


def sample(projects):
    started = datetime.now(UTC).isoformat()
    before = scoped_containers(projects)
    if not before:
        return {"started_at_utc": started, "status": "no_running_scoped_containers"}
    rows = docker("stats", "--no-stream", "--no-trunc", "--format", "{{json .}}", *sorted(before))
    after = scoped_containers(projects)
    try:
        values = measurements(rows, before) if after == before else None
    except (ValueError, KeyError, TypeError) as error:
        return {"started_at_utc": started, "status": "invalid_counter_sample", "error_type": type(error).__name__}
    if values is None:
        return {"started_at_utc": started, "status": "scope_changed_during_sample"}
    return {"started_at_utc": started, "finished_at_utc": datetime.now(UTC).isoformat(), "status": "sampled",
            "sampled_memory_bytes": sum(row["memory_bytes"] for row in values),
            "sampled_cpu_percent": round(sum(row["cpu_percent"] for row in values), 2),
            "containers": values}


def measure(projects, samples, interval_seconds):
    if len(projects) != len(set(projects)) or not projects or not all(PROJECT.fullmatch(project) for project in projects):
        raise ValueError("Use distinct, explicit local qualification project names")
    if samples < 1 or interval_seconds < 1:
        raise ValueError("Provide a positive sample count and interval")
    rows = []
    for index in range(samples):
        started = time.monotonic()
        try:
            rows.append(sample(projects))
        except (subprocess.SubprocessError, OSError) as error:
            rows.append({"started_at_utc": datetime.now(UTC).isoformat(), "status": "docker_sample_unavailable",
                         "error_type": type(error).__name__})
        if index + 1 < samples:
            time.sleep(max(0, interval_seconds - (time.monotonic() - started)))
    sampled = [row for row in rows if row["status"] == "sampled"]
    return {"schema_version": "native-resource-samples-v1", "projects": sorted(projects),
            "requested_interval_seconds": interval_seconds, "requested_samples": samples,
            "sample_count": len(sampled), "samples": rows,
            "peak_sampled_memory_bytes": max((row["sampled_memory_bytes"] for row in sampled), default=None),
            "peak_sampled_cpu_percent": max((row["sampled_cpu_percent"] for row in sampled), default=None),
            "block_io_scope": "sampled_container_counters_not_disk_occupancy",
            "peak_scope": "observed_complete_samples_lower_bounds"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", action="append", required=True)
    parser.add_argument("--samples", type=int, default=1)
    parser.add_argument("--interval-seconds", type=int, default=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("Use a fresh resource receipt path")
    report = measure(args.project, args.samples, args.interval_seconds)
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(report, output, indent=2, sort_keys=True, allow_nan=False)
        output.write("\n")


if __name__ == "__main__":
    main()
