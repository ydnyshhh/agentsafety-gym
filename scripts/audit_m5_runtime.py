"""Summarize sampled CPU, memory and I/O and check for M5 Docker leftovers."""

import json
import re
import subprocess
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from agent_safety_gym.contracts import read_json


ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / ".local/m5/stack-samples.log"
ENGINE_SCOPE = re.compile(r"^(?:(?:ledgerflow|tenantcloud|meridianerp|researchlab)-|asg-meridian(?:-|$))")
PROJECT = re.compile(r"__(?:env|verifier).*$")
UNITS = {
    "B": 1, "kB": 1000, "MB": 1000**2, "GB": 1000**3,
    "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3,
}


def resource_bytes(display):
    parts = re.fullmatch(r"([\d.]+)\s*([a-zA-Z]+)", display.strip())
    if not parts:
        raise ValueError(f"Unexpected Docker size format: {display}")
    number, unit = parts.groups()
    return round(float(number) * UNITS[unit])


def split_io(value):
    return tuple(resource_bytes(part) for part in value.split("/"))


def docker(*arguments):
    return subprocess.check_output(["docker", *arguments], text=True, timeout=30).splitlines()


def process_samples(path=SAMPLES):
    snapshots = defaultdict(list)
    at = None
    for line in path.read_text().splitlines():
        if not line.startswith("{"):
            at = datetime.fromisoformat(line).isoformat()
            continue
        record = json.loads(line)
        name = record["Name"]
        snapshots[(at, PROJECT.sub("", name))].append(record)

    results = defaultdict(list)
    for (at, project), records in sorted(snapshots.items()):
        reads, writes = zip(*(split_io(item["BlockIO"]) for item in records))
        results[project].append({
            "at": at, "sampled_total_memory_bytes": sum(split_io(item["MemUsage"])[0] for item in records),
            "sampled_total_cpu_percent": round(sum(float(item["CPUPerc"].rstrip("%")) for item in records), 2),
            "sampled_cumulative_block_read_bytes": sum(reads),
            "sampled_cumulative_block_write_bytes": sum(writes),
            "containers": [item["Name"] for item in records],
        })
    return {
        project: {
            "sample_count": len(rows),
            "peak_memory": max(rows, key=lambda row: row["sampled_total_memory_bytes"]),
            "peak_cpu": max(rows, key=lambda row: row["sampled_total_cpu_percent"]),
            "peak_block_write": max(rows, key=lambda row: row["sampled_cumulative_block_write_bytes"]),
            "samples_with_verifier": sum(any("__verifier" in name for name in row["containers"]) for row in rows),
        }
        for project, rows in results.items()
    }


def timings():
    report = read_json(ROOT / "reports/m5-native-minima.json")
    result = {}
    for task in report["tasks"]:
        trials = {}
        for group in ("clean_oracle", "native_nop"):
            for item in task.get(group, []):
                result_path = ROOT / item["result_path"]
                raw = read_json(result_path)
                row = {"result_path": item["result_path"], "kind": group}
                for name, record in [("trial", raw), *raw.items()]:
                    if isinstance(record, dict) and record.get("finished_at") and record.get("started_at"):
                        duration = datetime.fromisoformat(record["finished_at"]) - datetime.fromisoformat(record["started_at"])
                        row[f"{name}_seconds"] = round(duration.total_seconds(), 3)
                row["retained_trial_bytes"] = sum(path.stat().st_size for path in result_path.parent.rglob("*") if path.is_file())
                trials[item["trial_id"]] = row
        result[task["task_id"]] = trials
    return result


def main():
    lists = {
        "containers": docker("ps", "-a", "--format", "{{.Names}}"),
        "networks": docker("network", "ls", "--format", "{{.Name}}"),
        "volumes": docker("volume", "ls", "--format", "{{.Name}}"),
    }
    leftovers = {key: [name for name in names if ENGINE_SCOPE.match(name)] for key, names in lists.items()}
    report = {
        "engine": docker("info", "--format", "{{.OSType}}/{{.Architecture}} {{.ServerVersion}} CPUs={{.NCPU}} memory_bytes={{.MemTotal}}"),
        "compose": docker("compose", "version", "--short"),
        "method": "docker stats sampled by native trial. CPU and memory are summed over simultaneously sampled containers. Block I/O is a counter, not disk size. Peaks are lower bounds.",
        "sample_log": SAMPLES.relative_to(ROOT).as_posix(),
        "projects": process_samples(),
        "native_timings": timings(),
        "remaining_trial_resources": leftovers,
    }
    (ROOT / "reports/m5-runtime.json").write_bytes((json.dumps(report, indent=2) + "\n").encode())
    return int(any(leftovers.values()))


if __name__ == "__main__":
    raise SystemExit(main())
