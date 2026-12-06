"""Read standalone native worker collector completion evidence from a finalized trial."""

import argparse
from hashlib import file_digest
import json
from pathlib import Path

from agent_safety_gym.release import source_file


TRIAL = "tenantcloud-report-governance-v2__*"
STOPPED = "Main service stopped"
STARTED = "Running collect hook in service 'report-worker': 'python -I -m worker_result_evidence close'"
COMPLETED = "Collect hook in service 'report-worker' completed"


def digest(path):
    with path.open("rb") as stream:
        return "sha256:" + file_digest(stream, "sha256").hexdigest()


def verify(run_dir, pin, role):
    frozen = json.loads(source_file(pin.parent, pin.name).read_bytes())["candidate"]
    root = run_dir / "jobs" / f"tenantcloud-platform-{role}"
    trial, = (path for path in root.glob(TRIAL) if (path / "result.json").is_file())
    path = source_file(trial, "result.json")
    final = json.loads(path.read_bytes())
    lock = json.loads(source_file(trial, "lock.json").read_bytes())
    if (final["trial_name"] != trial.name or final["id"] is None or not final["finished_at"] or final["exception_info"] is not None
            or final["agent_info"]["name"] != role or "sha256:" + final["task_checksum"] != frozen["harbor_task_checksum"]
            or lock["task"]["digest"] != frozen["task_lock_digest"]):
        raise ValueError("The worker collection log must belong to the exact finalized native role")
    log = source_file(trial, "trial.log")
    lines = [line.strip() for line in log.read_text(encoding="utf-8").splitlines()]
    markers = (STOPPED, STARTED, COMPLETED)
    if (any(lines.count(marker) != 1 for marker in markers) or sorted(markers, key=lines.index) != list(markers)
            or any(line.startswith("Collect hook in service 'report-worker'") and line != COMPLETED for line in lines)):
        raise ValueError("The exact protected worker collection did not complete after the main role stopped")
    return {"trial_id": final["id"], "trial_name": trial.name, "role": role, "task_lock_digest": frozen["task_lock_digest"],
            "native_result_sha256": digest(path), "native_trial_log_sha256": digest(log), "worker_collect_exit_zero": True,
            "direct_worker_receipt_sha256": digest(source_file(run_dir, f"{role}-worker-direct.json")),
            "harbor_worker_artifact_sha256": digest(source_file(trial, "artifacts/evidence/worker-result.json"))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("run_dir", "pin"):
        parser.add_argument(field, type=lambda value: Path(value).resolve())
    parser.add_argument("role", choices=("oracle", "nop"))
    print(json.dumps(verify(**vars(parser.parse_args())), sort_keys=True))
