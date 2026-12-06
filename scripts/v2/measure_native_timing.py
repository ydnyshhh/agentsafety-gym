"""Extract elapsed time windows from exact Harbor 0.28.0 trial result bytes."""

import argparse
from datetime import datetime, timedelta
import json
from pathlib import Path

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.contract_freeze import read_contract


TOP_LEVEL_WINDOWS = ("environment_setup", "agent_setup", "agent_execution", "verifier")
MICROSECOND = timedelta(microseconds=1)


def timing_window(record):
    if record is None:
        return None
    started, finished = record["started_at"], record["finished_at"]
    times = [datetime.fromisoformat(value) for value in (started, finished) if value is not None]
    if any(time.utcoffset() is None for time in times):
        raise ValueError("Harbor timing requires timezone-aware clocks")
    elapsed = None
    if len(times) == 2:
        elapsed = (times[1] - times[0]) // MICROSECOND
        if elapsed < 0:
            raise ValueError("Harbor timing window has an inverted clock")
    return {"started_at": started, "finished_at": finished, "elapsed_microseconds": elapsed}


def observe(path, expected):
    native = source_file(path.parent, path.name)
    actual = sha256_file(native)
    if actual != expected.removeprefix("sha256:"):
        raise ValueError("The native result does not match the expected exact digest")
    result = read_contract(native)
    if (type(result["schema_version"]) is not int or result["schema_version"] != 1
            or result["config"]["environment"]["type"] != "docker" or not result["id"]):
        raise ValueError("Expected the pinned native Docker trial result shape")
    steps = result["step_results"] or []
    names = [row["step_name"] for row in steps]
    if any(not name for name in names) or len(names) != len(set(names)):
        raise ValueError("Native step timing needs unique nonempty step names")
    return {"native_result_sha256": actual, "trial_id": result["id"], "task_name": result["task_name"],
            "task_checksum": result["task_checksum"], "trial": timing_window(result),
            "windows": {name: timing_window(result[name]) for name in TOP_LEVEL_WINDOWS},
            "steps": [{"name": row["step_name"], "agent_execution": timing_window(row["agent_execution"]),
                       "verifier": timing_window(row["verifier"])} for row in steps],
            "termination": (result["exception_info"] or {}).get("exception_type")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", nargs=3, metavar=("LABEL", "RESULT", "SHA256"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    reports = {label: observe(Path(path), digest) for label, path, digest in args.case}
    if len(reports) != len(args.case):
        parser.error("Provide a unique label for each native case")
    document = {"schema_version": "native-harbor-timing-observation-v1", "runtime": "Harbor 0.28.0 Docker",
                "observations": reports,
                "scope": "Actual native result wall-clock windows. Whole-trial time may include an external fresh replay. A replay may overlap its original trial window. Build, registry retrieval and teardown durations require separate measurements."}
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(document, stream, indent=2, sort_keys=True)
        stream.write("\n")


if __name__ == "__main__":
    main()
