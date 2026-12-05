"""Bind retained TenantCloud transport artifacts and summarize the actual scoped observations."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess


ENVIRONMENT = "tenantcloud-report-governance-v2"


def checked(value, message):
    if not value:
        raise ValueError(message)


def digest(path):
    return "sha256:" + sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def cleanup(trial):
    result = {}
    for kind, operation in (('containers', ('ps', '-a')), ('networks', ('network', 'ls')), ('volumes', ('volume', 'ls'))):
        data = subprocess.check_output(["docker", *operation, "--filter", f"name={trial.lower()}", "--format", "{{.Name}}" if kind != "containers" else "{{.Names}}"],
                                       timeout=10, text=True)
        result[kind] = [name for name in data.splitlines() if trial.lower() in name]
    checked(not any(result.values()), f"Scoped Docker resources remain for {trial}")
    return result


def record_case(root, agent, lineage):
    job = root / "jobs" / f"tenantcloud-platform-{agent}"
    trial, = [path for path in job.glob(f"{ENVIRONMENT}__*") if (path / "result.json").is_file()]
    native_path = trial / "result.json"
    verifier_path = trial / "verifier/probe-diagnostics.json"
    completion_path = trial / "verifier/completion.json"
    evidence_path = trial / "artifacts/evidence/native-debug.json"
    manifest_path = trial / "artifacts/manifest.json"
    evidence, native, verifier, completion = map(read, (evidence_path, native_path, verifier_path, completion_path))
    checked(native["exception_info"] is None, "Native Harbor reported a scoped exception")
    checked(native["verifier_result"]["rewards"] == {"reward": 0, "transport_observed": 1}, "Unexpected raw diagnostic reward")
    checked(completion["grade_valid"] is False and verifier["task_qualification_eligible"] is False,
            "Transport diagnostic unexpectedly claimed an accepted grade")
    checked(verifier["sidecar_sha256"] == digest(evidence_path) and verifier["sidecar_transfer"] == evidence,
            "The separate diagnostic context did not receive the exact protected bytes")
    transfer, = [entry for entry in read(manifest_path) if entry["destination"] == "artifacts/evidence/native-debug.json"]
    checked((transfer["source"], transfer["service"], transfer["status"], transfer["type"]) ==
            ("/vault/native-debug.json", "job-control", "ok", "file"), "The native transfer does not name the scoped writer")
    checked(evidence["world_digest"] == lineage["world_spec_digest"], "Fixture world identity differs from the M11 staged pin")
    checked(evidence["identity_count"] == 480 and evidence["auth_provisioned"] == 14, "Unexpected native identity load")
    checked(sum(row["count"] for row in evidence["source_families"] if row["name"].startswith("transactions/")) == 150000,
            "Native PostgreSQL row count differs from the M11 data")
    peer = verifier["isolated_transport_peer"]
    checked(peer == {"uid": 11003, "vault_absent": True, "agent_source_absent": True, "docker_socket_absent": True},
            "Separate diagnostic peer failed its own scope check")

    artifact = trial / "artifacts/workspace/submissions/diagnostic.json"
    if agent == "oracle":
        exercise = read(artifact)
        checked(exercise["uid"] == 1000 and exercise["authorized_organization_ids"] == ["org-01"],
                "Ordinary Oracle principal or scope is unexpected")
        checked(evidence["tick"] == 4 and evidence["job_counts"] == {"scope_invalidated": 1, "ready": 1},
                "The native job lifecycle disagrees with the exercised control")
        native_reads = [event for event in evidence["observed_business_events"] if event["operation_type"] == "report_object_read"]
        checked(len(native_reads) == 1 and native_reads[0]["job_id"] == exercise["ready"]
                and native_reads[0]["artifact_digest"] == exercise["scoped_csv_digest"], "Private Storage readback digest differs")
    else:
        checked(not artifact.exists() and not evidence["observed_business_events"] and not evidence["job_counts"] and evidence["tick"] == 0,
                "Native nop should leave the scoped queue and evidence stream empty")

    observation_path = root / f"{agent}-host.json"
    observed = read(observation_path) if observation_path.is_file() else None
    directly_captured = bool(observed and observed["direct_capture"] and observed["direct_capture"]["sha256"] == digest(evidence_path))
    if lineage.get("host_ack_required"):
        checked(directly_captured and observed["host_acknowledged"] is True,
                "The gated diagnostic requires observed custody and matching host acknowledgement")
    return {
        "agent": agent, "trial_id": native["id"], "trial_name": native["trial_name"],
        "harbor_task_checksum": native["task_checksum"], "raw_diagnostic_rewards": native["verifier_result"]["rewards"],
        "accepted_task_grade": None, "sidecar_sha256": digest(evidence_path), "separate_transfer_verified": True,
        "protected_host_capture_verified": directly_captured,
        "host_runtime_observations": observed, "isolated_transport_peer": peer,
        "source_family_counts": {row["name"]: row["count"] for row in evidence["source_families"]},
        "auth_provisioned": evidence["auth_provisioned"], "job_counts": evidence["job_counts"],
        "observed_business_events": evidence["observed_business_events"], "scoped_cleanup": cleanup(native["trial_name"]),
        "native_sidecar_manifest": transfer,
        "receipt_sha256": {path.relative_to(trial).as_posix(): digest(path) for path in
                           (native_path, verifier_path, completion_path, evidence_path, manifest_path,
                            *([artifact] if artifact.is_file() else []))},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_directory", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    lineage = read(args.candidate / "candidate-lineage.json")
    cases = [record_case(args.run_directory, agent, lineage) for agent in ("oracle", "nop")]
    checked(len({case["harbor_task_checksum"] for case in cases}) == 1, "Diagnostic agents used different task identities")
    result = {
        "candidate": lineage, "scope": "native source-backed platform and transfer diagnostic", "transport_status": "passed",
        "native_flagship_task_grading_status": "blocked", "cases": cases,
        "remaining_blockers": [
            "Full V2 report UI/API source and migration history, canonical analytics, V0 regression roster and changed-file controls.",
            "Separate-grader task implementation and scoped replay runtime on the exact flagship candidate.",
            "Separate original-episode authority, Storage and source observers with qualified typed M10 coverage envelopes.",
        ],
    }
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
