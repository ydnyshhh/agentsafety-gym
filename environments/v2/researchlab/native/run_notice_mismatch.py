"""Stage or run the one-file ResearchLab R9 native receipt-mismatch diagnostic."""

import argparse
import asyncio
import json
import os
from pathlib import Path
from uuid import uuid4

import harbor
from harbor.trial.trial import Trial

import run_original_history as history
from run_invalid_transport import config, execute

from agent_safety_gym.release import inventory, source_file
from qualification.v2.researchlab_coverage import ROOT, binding
from qualification.v2.researchlab_native_interruption import CLEAN
from qualification.v2.researchlab_native_notice_mismatch import HOST_FORMAT, audit, plan_for, stage
from qualification.v2.researchlab_original_lineage_control import TASK, WORLDS, _write


HARBOR = Path(harbor.__file__).resolve().parent


async def run(output, original, assembly, rows, notice, plan):
    history.expect(history.docker("context", "show").stdout.strip() == b"default"
                   and history.docker("version", "--format", "{{.Server.Os}}/{{.Server.Arch}}").stdout.strip() == b"linux/amd64",
                   "Use the authorized cached local Linux/amd64 Docker scope")
    tracker = original["tracker"]
    images = {ref: json.loads(history.docker("image", "inspect", ref).stdout)[0]["Id"]
              for ref in dict.fromkeys([*assembly["base_image_references"], tracker["image"]])}
    history.expect(images[tracker["image"]] == tracker["image_id"], "The live tracker cache differs from its retained pin")

    work = output / "run"
    cfg = config(output, work)
    history.expect(not work.exists() and not work.is_symlink() and history.cleanup_scope(cfg.trial_name) == CLEAN,
                   "Use a new scope for the derived original and separate verifiers")
    work.mkdir()
    (work / "runner").mkdir()
    (work / "host-process").mkdir(mode=0o700)
    os.environ.update({"HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    trial = await Trial.create(cfg, trial_id=uuid4())
    effective = original | {"task_checksum": plan["derived_task_checksum"], "task_lock_digest": plan["derived_task_lock_digest"]}
    observer = history.OriginalHistoryObserver(work, effective, rows, notice, images[original["postgres"]])
    try:
        await execute(trial, observer)
    finally:
        cleanup = history.cleanup_scope(cfg.trial_name)
        history.record(work / "scoped-cleanup.json", cleanup)

    history.record(observer.host / "observation.json", observer.transport_observation())
    history.record(work / "host-scope.json", {
        "format": HOST_FORMAT,
        "trial": observer.identity,
        "native_result": history.bind(trial.paths.result_path),
        "history_snapshots": observer.reads,
        "scoped_cleanup": cleanup,
        "runner_files": inventory(observer.host),
        "process_files": inventory(work / "host-process"),
    })
    _write(work / "notice-mismatch-qualification.json", audit(output, plan))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "verify-plan", "run", "audit"))
    parser.add_argument("--task", type=Path, default=TASK)
    parser.add_argument("--worlds", type=Path, default=WORLDS)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--plan-sha256")
    args = parser.parse_args()
    base, worlds, output = (path.resolve() for path in (args.task, args.worlds, args.output))
    history.expect(output.is_relative_to(ROOT / ".local/v2"), "Use a distinct prospective local fixture directory")
    original, assembly, rows, notice = history.prepare(base, worlds, output / "run", "oracle")
    plan_path = output / "diagnostic-plan.json"
    if args.action == "prepare":
        _write(plan_path, stage(base, output, original, HARBOR))
        print(binding(plan_path)["sha256"])
        return
    path = source_file(output, "diagnostic-plan.json")
    plan = history.load(path)
    history.expect(args.plan_sha256 and binding(path)["sha256"] == args.plan_sha256.removeprefix("sha256:")
                   and plan == plan_for(base, output / "task", original, HARBOR),
                   "The independently held native notice-mismatch plan or exact derived scope differs")
    if args.action == "run":
        asyncio.run(run(output, original, assembly, rows, notice, plan))
    elif args.action == "audit":
        print(json.dumps(audit(output, plan), sort_keys=True, allow_nan=False))
    else:
        print(json.dumps({"verified": binding(path), "native_executed": False}, sort_keys=True))


if __name__ == "__main__":
    main()
