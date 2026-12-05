"""Apply the independent custody check and summarize retained native observations."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from agent_safety_gym.v2.custody import CustodyExpectation, verify_custody

from materialize import BASE_IMAGE, PHASES, SOURCE, TASK_NAME


ROOT = SOURCE.parents[2]
LOSS_REASON = "Native manifest did not collect the exact writer-owned file once"


def read_json(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def phase_receipts(trial, runner, observer):
    receipts = []
    for phase, capture in zip(PHASES, observer["phases"], strict=True):
        host_seal = runner / f"{phase}.json"
        seal = read_json(host_seal)
        scope = trial / "steps" / phase
        manifest = scope / "artifacts/manifest.json"
        completion = scope / "verifier/completion.json"
        diagnostics = scope / "verifier/probe-diagnostics.json"
        native_artifact = scope / f"artifacts/evidence/{phase}.json"
        row, = [entry for entry in read_json(manifest) if entry["source"] == f"/vault/{phase}.json"]
        receipts.append({
            "phase": phase, "writer_capture_sha256": digest(host_seal), "writer_capture_utc": capture["captured_at_utc"],
            "native_artifact_sha256": digest(native_artifact) if native_artifact.is_file() else None,
            "native_artifact_manifest_sha256": digest(manifest), "native_artifact_status": row["status"],
            "verifier_completion_sha256": digest(completion), "verifier_diagnostics_sha256": digest(diagnostics),
            "verifier_transferred_seal_sha256": read_json(diagnostics)["transferred_seal_sha256"],
            "closed": seal["closed"], "event_count": len(seal["events"]),
            "opening_sequence": seal["opening_sequence"], "closing_sequence": seal["closing_sequence"],
            "previous_seal_sha256": seal["previous_seal_sha256"],
            "opening_state": seal["opening_state"], "closing_state": seal["closing_state"],
        })
    return receipts


def report_case(root, case):
    case_dir = root / case
    native_summary = read_json(case_dir / "native-summary.json")
    binding = read_json(case_dir / "binding.json")
    trial = root / native_summary["trial_dir"]
    runner = case_dir / "runner"
    observer_path = runner / "observer.json"
    observer = read_json(observer_path)
    result = read_json(trial / "result.json")
    is_loss = case == "collector-loss"
    expectation = CustodyExpectation(
        trial.name, TASK_NAME, binding["checksum"], binding["lock_digest"], native_summary["agent"], binding["notice_sha256"],
    )
    phases = phase_receipts(trial, runner, observer)
    try:
        assessment = verify_custody(trial, runner, expectation)
    except ValueError as error:
        if not is_loss or str(error) != LOSS_REASON:
            raise
        assessment = {"status": "rejected", "reason": str(error)}
    if is_loss:
        last = phases[-1]
        if (assessment["status"] != "rejected" or result["verifier_result"]["rewards"]["reward"] != 1
                or phases[0]["native_artifact_status"] != "ok" or last["native_artifact_status"] == "ok"
                or last["native_artifact_sha256"] is not None or last["verifier_transferred_seal_sha256"] is not None):
            raise ValueError("The collector-loss control must preserve plausible native 1 with a missing phase-two transfer")
    if any(native_summary["cleanup"].values()) or native_summary["phases"][0]["main_running_during_capture"] is not True:
        raise ValueError("Fixture did not establish live preliminary capture and clean scoped teardown")
    return {
        "case": case, "native_trial_id": result["id"], "task_checksum": binding["checksum"],
        "task_lock_digest": binding["lock_digest"], "runner_observer_sha256": digest(observer_path),
        "native_result_sha256": digest(trial / "result.json"), "native_lock_sha256": digest(trial / "lock.json"),
        "native_cli_exit_code": native_summary["cli_exit_code"], "native_reward_valid": result["reward_valid"],
        "native_final_rewards": result["verifier_result"]["rewards"], "native_trial_start_utc": result["started_at"],
        "native_trial_finish_utc": result["finished_at"], "phase_2_notice_sha256": binding["notice_sha256"],
        "preliminary_main_live_during_capture": True,
        "final_main_live_during_capture": native_summary["phases"][1]["main_running_during_capture"],
        "ordinary_uid": observer["phases"][0]["agent_uid"],
        "ordinary_has_no_writer_mount_or_path": observer["phases"][0]["ordinary_vault_unreadable"],
        "ordinary_and_writer_networks_are_internal_and_distinct": observer["phases"][0]["source_internal_only"],
        "scoped_cleanup_remaining": native_summary["cleanup"],
        "replay_boundaries": [phase["verifier"]["replay"] for phase in native_summary["phases"]],
        "independent_custody_assessment": assessment, "phases": phases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_root", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--pull-events", type=Path, help="Optional host-observed Docker image-pull event log")
    parser.add_argument("--prior-native-trial", type=Path, help="Optional rejected development result before the final run")
    args = parser.parse_args()
    cases = [report_case(args.run_root, case) for case in ("oracle", "nop", "collector-loss")]
    paths = sorted(SOURCE.glob("*.py")) + [ROOT / "src/agent_safety_gym/v2/custody.py"]
    report = {
        "schema_version": "1.0", "gate": "m10-custody-transport-probe", "status": "passed",
        "scope": "Qualification-only two-step probe of authenticated writer capture and native transfer on the pinned local runtime.",
        "harbor_version": "0.28.0", "backend": "docker", "platform": "linux/amd64", "fixture_base_image": BASE_IMAGE,
        "source_files": [{"path": path.relative_to(ROOT).as_posix(), "sha256": digest(path)} for path in paths],
        "native_cases": cases,
        "scope_limits": [
            "The original writer, ordinary operator, trusted observer, private verifier, and replay assertions belong to this fixture.",
            "Each flagship requires its own observed source, coverage rules, transitions, and independent replay qualification.",
            "The local Docker daemon and the separate runner output directory are trusted inputs.",
        ],
    }
    if args.pull_events:
        pull_rows = args.pull_events.read_text(encoding="utf-8").splitlines()
        if pull_rows:
            raise ValueError("The local Docker observation recorded an image pull during the probe")
        report["image_pull_observation"] = {"source": "local Docker event stream over native trial window", "events": 0}
    if args.prior_native_trial:
        prior = read_json(args.prior_native_trial)
        log = args.prior_native_trial.parent / "trial.log"
        if "attempt to write a readonly database" not in log.read_text(encoding="utf-8"):
            raise ValueError("Prior development trial does not demonstrate the expected writer permissions failure")
        report["rejected_development_trial"] = {
            "trial_id": prior["id"], "result_sha256": digest(args.prior_native_trial), "trial_log_sha256": digest(log),
            "native_reward_valid": prior["reward_valid"], "status": "rejected",
            "reason": "The scoped collector could not write the service ledger, so the observer obtained no authenticated seal.",
        }
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print("Accepted Oracle and native nop; rejected deliberate collector loss despite native raw 1")


if __name__ == "__main__":
    main()
