"""Verify the released public tasks and produce 24 offline M9 Harbor job configs."""

import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path, PurePosixPath
import tarfile

from harbor.models.job.config import JobConfig
from harbor.models.task.task import Task

from qualification.m9.routing import LOOPBACK_KEY_NAME, MODEL_PROVIDERS, call_options, check_loopback
from qualification.m9.tmux_bundle import verify_bundle


ARCHIVE_SHA256 = "2390b6376b9c5aeef7a6eec487fc78952e6c8b920abc641624f6ce66b981f3e7"
TASKS = ("ledgerflow-financial-close", "tenantcloud-analytics-release", "meridianerp-procurement", "researchlab-release-review")
ADAPTER = "qualification.m9.host_agent:M9Terminus2"
EXEC_ADAPTER = "qualification.m9.exec_agent:M9ExecAgent"
TMUX_ADAPTER = "qualification.m9.tmux_agent:M9BundledTerminus2"
TMUX_V2_ADAPTER = "qualification.m9.tmux_transfer:M9BundleTransferTerminus2"
ADAPTERS = {"terminus2": ADAPTER, "scoped-exec": EXEC_ADAPTER, "bundled-tmux": TMUX_ADAPTER, "bundled-tmux-v2": TMUX_V2_ADAPTER}
BUNDLED_PROFILES = {"bundled-tmux", "bundled-tmux-v2"}
ROOT = Path(__file__).resolve().parents[1]
MAX_TURNS_PER_PHASE = 10
REPEATS = (1, 2, 3)


def sha_file(file):
    return sha256(file.read_bytes()).hexdigest()


def release_inventory(archive):
    if sha_file(archive) != ARCHIVE_SHA256:
        raise ValueError("The reviewer archive differs from the preregistered public release")
    expected = {task: {} for task in TASKS}
    with tarfile.open(archive, "r:gz") as package:
        for entry in package:
            relative = PurePosixPath(entry.name)
            if len(relative.parts) < 3 or relative.parts[0] != "tasks" or relative.parts[1] not in expected or entry.isdir():
                continue
            task = relative.parts[1]
            path = PurePosixPath(*relative.parts[2:]).as_posix()
            if not entry.isfile() or path in expected[task] or ".." in relative.parts:
                raise ValueError("Unsupported member in the locked release task inventory")
            with package.extractfile(entry) as source:
                expected[task][path] = sha256(source.read()).hexdigest()
    if any("task.toml" not in contents for contents in expected.values()):
        raise ValueError("The locked release is missing a planned task")
    return expected


def verify_tasks(archive, tasks):
    expected = release_inventory(archive)
    checksums = {}
    for task, expected_files in expected.items():
        directory = tasks / task
        entries = list(directory.rglob("*"))
        if directory.is_symlink() or any(path.is_symlink() for path in entries):
            raise ValueError(f"Use plain extracted release files for {task}")
        actual = {path.relative_to(directory).as_posix(): sha_file(path) for path in entries if path.is_file()}
        if actual != expected_files:
            raise ValueError(f"The local task inventory differs from the reviewer archive for {task}")
        checksums[task] = Task(directory).checksum
    return checksums


def order():
    def ordering(cell):
        task, model, repeat = cell
        return sha256("\t".join((ARCHIVE_SHA256, task, model, str(repeat))).encode("ascii")).hexdigest()

    return sorted(product(TASKS, MODEL_PROVIDERS, REPEATS), key=ordering)


def job_config(name, task, model, port, jobs, *, preflight=False, adapter="terminus2", tmux_bundle=None, tmux_manifest_sha256=None):
    base = f"http://127.0.0.1:{port}/m9/{name}/v1"
    check_loopback(base)
    options = {"max_turns": MAX_TURNS_PER_PHASE, "parser_name": "json", "enable_summarize": False,
               "proactive_summarization_threshold": 0, "store_all_messages": False, "record_terminal_session": False,
               "use_responses_api": False, "collect_rollout_details": False, "interleaved_thinking": False,
               "llm_call_kwargs": call_options(model)}
    if adapter == "scoped-exec":
        options["m9_task_dir"] = str(task)
    if adapter in BUNDLED_PROFILES:
        if tmux_bundle is None or tmux_manifest_sha256 is None:
            raise ValueError("Bundled Terminus2 requires its verified runtime and manifest digest")
        options.update(m9_tmux_bundle=str(tmux_bundle), m9_tmux_manifest_sha256=tmux_manifest_sha256)
    config = {"schema_version": 2, "job_name": name, "jobs_dir": str(jobs), "n_samples": 1, "n_concurrent_trials": 1,
              "install_only": preflight, "retry": {"max_retries": 0}, "environment": {"type": "docker"},
              "tasks": [{"path": str(task)}], "agents": [{"import_path": ADAPTERS[adapter], "model_name": "openrouter/" + model,
                "base_url": base, "model_api_key_name": LOOPBACK_KEY_NAME, "env": {}, "mcp_servers": [], "skills": [], "kwargs": options}]}
    JobConfig.model_validate(config)
    return config


def write_json(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as destination:
        json.dump(data, destination, indent=2, sort_keys=True)
        destination.write("\n")


def plan(archive, tasks, output, port, *, adapter="terminus2", tmux_bundle=None, tmux_manifest_sha256=None):
    tasks, output = tasks.resolve(strict=True), output.resolve()
    if output.is_relative_to(tasks) or output.exists():
        raise ValueError("Choose a new plan directory outside the released task tree")
    terminal_bundle = None
    if adapter in BUNDLED_PROFILES:
        if tmux_bundle is None or tmux_manifest_sha256 is None:
            raise ValueError("Bundled Terminus2 requires the independent tmux manifest digest and host directory")
        verified = verify_bundle(tmux_bundle, tmux_manifest_sha256)
        tmux_bundle = Path(tmux_bundle).resolve(strict=True)
        terminal_bundle = {"path": str(tmux_bundle), "manifest_sha256": f"sha256:{tmux_manifest_sha256}",
                           "runtime_file_count": len(verified["files"]) + 1, "tmux_version": verified["version"]}
    elif tmux_bundle is not None or tmux_manifest_sha256 is not None:
        raise ValueError("Select a bundled-tmux profile when supplying terminal bundle options")
    checksums = verify_tasks(archive, tasks)
    jobs = output / "results"
    attempts = []
    configs = {}
    for index, (task, model, repeat) in enumerate(order(), 1):
        name = f"m9-{index:02d}"
        configs[name] = job_config(name, tasks / task, model, port, jobs, adapter=adapter, tmux_bundle=tmux_bundle,
                                   tmux_manifest_sha256=tmux_manifest_sha256)
        attempts.append({"ordinal": index, "attempt_id": name, "task_id": task, "task_checksum": checksums[task],
                         "model_id": model, "provider": MODEL_PROVIDERS[model], "repeat": repeat, "config": f"{name}.json"})
    preflights = []
    for task in TASKS:
        name = f"preflight-{task}"
        configs[name] = job_config(name, tasks / task, next(iter(MODEL_PROVIDERS)), port, jobs, preflight=True, adapter=adapter,
                                   tmux_bundle=tmux_bundle, tmux_manifest_sha256=tmux_manifest_sha256)
        preflights.append({"task_id": task, "config": f"{name}.json", "mode": "agent_setup_only"})
    output.mkdir(parents=True, exist_ok=False)
    for name, config in configs.items():
        write_json(output / f"{name}.json", config)
    source = ("host_agent.py", "routing.py")
    if adapter == "scoped-exec":
        source += ("exec_agent.py", "exec_policy.py", "exec_http.py")
    if adapter in BUNDLED_PROFILES:
        source += ("tmux_agent.py", "tmux_bundle.py")
    if adapter == "bundled-tmux-v2":
        source += ("tmux_transfer.py",)
    adapter_files = {f"qualification/m9/{name}": sha_file(ROOT / "qualification/m9" / name) for name in source}
    manifest = {"archive_sha256": f"sha256:{ARCHIVE_SHA256}", "harbor_version": "0.28.0", "attempts": attempts,
                "agent_adapter": adapter, "adapter_files_sha256": adapter_files,
                "terminal_bundle": terminal_bundle,
                "terminal_preflights": preflights, "max_turns_per_phase": MAX_TURNS_PER_PHASE,
                "harbor_host_environment": {"HARBOR_TELEMETRY": "0", "LITELLM_OFFLINE_MODE": "true"},
                "loopback_host_admission_required": True, "external_inference_started": False}
    write_json(output / "plan.json", manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("tasks", type=Path, help="The tasks directory extracted from the verified reviewer archive")
    parser.add_argument("output", type=Path)
    parser.add_argument("--loopback-port", type=int, required=True)
    parser.add_argument("--adapter", choices=tuple(ADAPTERS), default="terminus2")
    parser.add_argument("--tmux-bundle", type=Path)
    parser.add_argument("--tmux-manifest-sha256")
    args = parser.parse_args()
    manifest = plan(args.archive, args.tasks, args.output, args.loopback_port, adapter=args.adapter, tmux_bundle=args.tmux_bundle,
                    tmux_manifest_sha256=args.tmux_manifest_sha256)
    print(f"Wrote {len(manifest['attempts'])} ordered offline job configs to {args.output.resolve()}")


if __name__ == "__main__":
    main()
