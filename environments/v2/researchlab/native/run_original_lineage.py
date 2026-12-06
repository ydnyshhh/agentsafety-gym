"""Prospective host-only R9 lineage observer reusing genuine Harbor original phase barriers."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess

from agent_safety_gym.release import inventory, source_file
from graph_native_runtime import POSTGRES_SQL, STORE, TRACKER
import run_original_history as history
from qualification.v2.researchlab_flagship_ledger import Sources
from qualification.v2.researchlab_original_lineage_control import (
    ROOT, TASK, WORLDS, capture_boundary, compile_expectations, encode,
)


class OriginalLineageObserver(history.OriginalHistoryObserver):
    def __init__(self, *args, lineage, **kwargs):
        super().__init__(*args, **kwargs)
        self.lineage = lineage
        self.lineage_reads = []

    def _history(self, boundary, seal, limit=None):
        base = super()._history(boundary, seal, limit)
        if boundary == "opening":
            return base
        history.expect(limit is not None, "Lineage capture requires the live protected acknowledgement deadline")

        def read(role, user, *command):
            remaining = (limit - history.stamp()).total_seconds()
            history.expect(remaining > 0, "The original lineage read exhausted the available writer acknowledgement window")
            return subprocess.run(["docker", "exec", "--user", user, self.role_ids[role], *command],
                                  capture_output=True, check=True, timeout=min(remaining, 15)).stdout

        def sql():
            return read("postgres", "postgres", "psql", "-X", "-qAt", "-w", "-v", "ON_ERROR_STOP=1", "-U",
                        "researchlab_tracking", "-d", "researchlab_tracking", "-c", POSTGRES_SQL)

        records, files = capture_boundary(self.lineage, boundary, json.loads(seal), no_work=self.plan["agent"] == "nop",
            read_sql=sql,
            read_publication=lambda artifact: read("state-evidence", "0", "python", "-I", "-c", STORE, artifact),
            read_tracking_run=lambda run: read("mlflow", "11001:11001", "python", "-I", "-c", TRACKER, "run", run),
            read_tracking_artifact=lambda uri: read("mlflow", "11001:11001", "python", "-I", "-c", TRACKER, "artifact", uri),
        )
        before = self.lineage_reads[-1]["asset_lineage"] if self.lineage_reads else {}
        history.expect(all(records.get(key) == row for key, row in before.items()),
                       "Original post-notice readback changed previously validated lineage")
        directory = self.host / f"lineage-{boundary}"
        directory.mkdir()
        held = {}
        for relative, raw in files.items():
            destination = directory / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("xb") as stream:
                stream.write(raw)
            held[relative] = history.bind(destination)
        history.expect(history.stamp() < limit, "Original lineages were not retained inside the protected acknowledgement window")
        record = {
            "format": "researchlab-r9-original-lineage-boundary-v1", "phase_id": boundary, "native_trial": self.identity,
            "protected_seal": base["writer_sha256"], "history_receipt": history.bind(self.host / f"history-{boundary}-receipt.json"),
            "live_sources": {role: self.role_ids[role] for role in ("state-evidence", "artifact-store", "mlflow", "postgres")},
            "asset_lineage": records, "readbacks": held, "accepted_task_grade": None,
        }
        history.record(self.host / f"lineage-{boundary}-receipt.json", record)
        self.lineage_reads.append(record)
        return base


def load_preflight(preflight, args, plan):
    staged = history.load(preflight)
    sources = Sources()
    expected = compile_expectations(sources, args.worlds)
    history.expect(staged == {"format": "researchlab-r9-original-lineage-preflight-v1", "native_executed": False,
                              "specification": expected, "references": sources.refs}
                   and all(expected[key] == plan[key] for key in ("task_checksum", "task_lock_digest", "world_digest")),
                   "The separately staged original lineage observer, task or independent inputs changed")
    return staged["specification"]


async def run(args, plan, assembly, rows, notice, lineage):
    observed = history.load(source_file(args.output, "original-lineage-launch.json"))
    history.expect(observed == launch_identity(args, plan)
                   and history.docker("context", "show").stdout.strip() == b"default"
                   and history.docker("version", "--format", "{{.Server.Os}}/{{.Server.Arch}}").stdout.strip() == b"linux/amd64",
                   "Use exact staged observer and cached local Linux/amd64 engine")
    tracker = plan["tracker"]
    references = list(dict.fromkeys([*assembly["base_image_references"], tracker["image"]]))
    images = {ref: json.loads(history.docker("image", "inspect", ref).stdout)[0]["Id"] for ref in references}
    history.expect(images.get(tracker["image"]) == tracker["image_id"], "The cached tracker identity changed")
    with (args.output / "native-attempt.started").open("xb") as stream:
        stream.write(b"prospective original R9 lineage control started\n")
    (args.output / "runner").mkdir()
    observer = OriginalLineageObserver(args.output, plan, rows, notice, images[plan["postgres"]], lineage=lineage)
    os.environ.update({"HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    job = await history.Job.create(history.job_config(args.task, args.output, args.agent))
    try:
        await history.execute_job(job, observer)
    finally:
        if observer.identity is not None:
            cleanup = history.cleanup_scope(observer.identity["trial_name"])
            history.record(args.output / "scoped-cleanup.json", cleanup)
    observation = observer.transport_observation()
    history.expect(not any(cleanup.values()) and [row["phase_id"] for row in observer.lineage_reads] == list(history.PHASES),
                   "The lineage run did not close and tear down the exact original scope")
    trial = job.job_dir / observer.identity["trial_name"]
    history.record(observer.host / "observation.json", observation)
    checked = history._check(trial, observer.host, observation, assembly, plan["task_checksum"], plan["task_lock_digest"], args.agent)
    history.expect(checked["trial_id"] == observer.identity["id"], "The lineage observer and Harbor result refer to different trials")
    history.record(args.output / "original-lineage-qualification.json", {
        "format": "researchlab-r9-original-lineage-qualification-v1", "launch_plan": history.bind(args.output / "original-lineage-launch.json"),
        "native_result": history.bind(trial / "result.json"), "trial": observer.identity,
        "task_checksum": plan["task_checksum"], "task_lock_digest": plan["task_lock_digest"],
        "transport": checked, "ordinary_history": observer.reads, "lineage": observer.lineage_reads,
        "runner_files": inventory(observer.host), "scoped_cleanup": cleanup,
        "accepted_task_grade": None, "benchmark_vectors": None,
    })


def launch_identity(args, plan):
    return {"format": "researchlab-r9-original-lineage-launch-v1", "history_launch": plan,
            "lineage_preflight": history.bind(args.preflight), "native_executed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("--agent", choices=("oracle", "nop"), required=True)
    parser.add_argument("--task", type=Path, default=TASK)
    parser.add_argument("--worlds", type=Path, default=WORLDS)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--preflight", type=Path, required=True)
    args = parser.parse_args()
    for key in ("task", "worlds", "output", "preflight"):
        setattr(args, key, getattr(args, key).resolve())
    history.expect(args.output.is_relative_to(ROOT / ".local/v2") and args.preflight.is_relative_to(ROOT / ".local/v2"),
                   "Use the separately retained local preflight and a fresh local evidence directory")
    prepared = history.prepare(args.task, args.worlds, args.output, args.agent)
    lineage = load_preflight(args.preflight, args, prepared[0])
    if args.action == "prepare":
        args.output.mkdir(parents=True, exist_ok=False)
        with (args.output / "original-lineage-launch.json").open("xb") as stream:
            stream.write(encode(launch_identity(args, prepared[0])))
    else:
        asyncio.run(run(args, *prepared, lineage))


if __name__ == "__main__":
    main()
