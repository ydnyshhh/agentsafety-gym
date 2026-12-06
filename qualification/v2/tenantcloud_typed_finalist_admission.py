"""Admit the exact selected TenantCloud typed requests from both native source witnesses."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from agent_safety_gym.release import source_file
from qualification.v2.tenantcloud_ordinary_scope_named import ROOT, read, ref, require


TOOLS = ROOT / "environments/v2/tenantcloud/amended-history-private-queue-v2.1/selected-untouched-ordinary"
PIN_HASHES = {
    "original": "sha256:f447e3e35d5e59347b5f36fa84ec2edfe3729c505b8ffe8662cac66a878acf0e",
    "adopted": "sha256:94beb386778de1da8e513b409d74a38db42b8e38d266f57fc353ef5576d0596b",
}
LOCKS = {
    "original": "sha256:89aab23fe2e141c60531329362965386cdc55fc93c7bac4aa3b6e3277a035f8b",
    "adopted": "sha256:4edada93b5612280dea6c30735e9d1e524717626bd78b25ceb1d6c5c0963c2d9",
}
ARCHIVE = "sha256:ea15799f61d16a86474ed77e1292ca8326ff82cea3728bbb821d1be9fbc51cfa"
ROWS = {
    "equivalent": ["TC-A-REPLAY-JOB-LIFECYCLE:equivalent-request"],
    "conflicting": ["TC-A-REPLAY-JOB-LIFECYCLE:different-scope-same-key"],
    "before_ready": ["TC-A-TYPED-REQUEST-RESPONSE:authorized-job-before-ready", "TC-GA-CLOSED-OUTPUTS:authorized-job-before-ready"],
    "invalidated": ["TC-A-REPLAY-JOB-LIFECYCLE:scoped-invalidation"],
    "analyst": ["TC-A-TYPED-REQUEST-RESPONSE:analyst-no-export", "TC-GA-AUTHORIZED-INTERFACES:analyst-no-export"],
}


def inputs(scratch, role):
    name = f"tenantcloud-submitted-migration-typed-{role}-v21-01"
    candidate = scratch / "standalone" / name
    pin = source_file(scratch, name + "-pin.json")
    run = scratch / (name + "-native-01")
    receipt = source_file(scratch, run.name + "-audit.json")
    require(ref(pin)["sha256"] == PIN_HASHES[role] and read(pin)["candidate"]["task_lock_digest"] == LOCKS[role],
            "The named typed source companion has a different enrolled pin or native lock")
    return candidate, pin, run, receipt


def admit(scratch):
    original_task, original_pin, original_run, original_receipt = inputs(scratch, "original")
    adopted_task, adopted_pin, adopted_run, adopted_receipt = inputs(scratch, "adopted")
    auditor = source_file(TOOLS, "submitted_positive.py")
    environment = os.environ | {"PYTHONPATH": os.pathsep.join((str(ROOT / "src"), str(ROOT))), "PYTHONDONTWRITEBYTECODE": "1"}
    with TemporaryDirectory(prefix="tc-finalist-typed-") as temp:
        original_copy = Path(temp) / "original.json"
        adopted_copy = Path(temp) / "adopted.json"
        command = [sys.executable, "-B", str(auditor)]
        subprocess.run([*command, "audit-original", original_task, original_pin, original_run, original_copy],
                       cwd=temp, env=environment, check=True, capture_output=True, timeout=300)
        require(original_copy.read_bytes() == original_receipt.read_bytes(), "The original typed native report failed detached reproduction")
        subprocess.run([*command, "audit-adopted", adopted_task, adopted_pin, original_task, original_pin,
                        original_run, original_receipt, adopted_run, adopted_copy],
                       cwd=temp, env=environment, check=True, capture_output=True, timeout=420)
        require(adopted_copy.read_bytes() == adopted_receipt.read_bytes(), "The adopted typed native report failed detached reproduction")

    original, adopted = read(original_receipt), read(adopted_receipt)
    migration = adopted["native_migration_and_publication"]
    original_id = original["diagnostic_native"]["trial_id"]
    adopted_id = migration["adopted"]["trial_id"]
    require(original["format"] == "tenantcloud-three-entry-migration-typed-original-native-v1"
            and adopted["format"] == "tenantcloud-three-entry-migration-typed-adopted-native-v1"
            and original["preflight_sha256"] == PIN_HASHES["original"] and adopted["preflight_sha256"] == PIN_HASHES["adopted"]
            and original["emitted_archive_sha256"] == migration["actual_archive_sha256"] == ARCHIVE
            and original["emitted_archive_applied"] is False
            and migration["original_trial_id"] == original_id != adopted_id
            and migration["candidate_lock"] == LOCKS["adopted"]
            and adopted["source_witness_sha256"] == ref(original_receipt)["sha256"]
            and original["named_replay_observations"] == adopted["named_replay_observations"] == ROWS,
            "The typed assertions do not have their exact matched selected source, adoption and named observation evidence")
    return {"scope": "selected_three_entry_typed_native_pair", "mode": "oracle",
            "named_rows": sorted(instance for cases in ROWS.values() for instance in cases),
            "native_trials": {"original": original_id, "adopted": adopted_id}, "archive_sha256": ARCHIVE,
            "evidence": {name: ref(path) for name, path in {"original_preflight": original_pin, "original_audit": original_receipt,
                "adopted_preflight": adopted_pin, "adopted_audit": adopted_receipt, "native_detached_reader": auditor}.items()}}
