"""Reopen the approved Oracle's exact, independent lifecycle controls."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.assertion_coverage import AssertionObservation, QualifiedReceipt, SourceUse, assertion_rows
from qualification.v2 import tenantcloud_lifecycle_unchanged as unchanged
from qualification.v2.single_step_evidence import REPLAY, read_json, require_original_identity, require_replay_origin, tagged
from qualification.v2.tenantcloud_submission_grade import ROOT, frozen_json
from qualification.v2.tenantcloud_v0_baseline_admission import selected_sources


LOCAL, TOOLS, TASK = unchanged.LOCAL, unchanged.TOOLS, unchanged.TASK
FORMAT = "tenantcloud-adopted-lifecycle-m12-readback-v1"
RECEIPT_PREFIX = "nested-adopted-lifecycle/"
PINNED = {
    "terminal": ("sha256:8edbc031df8430d14be8fb156c7f8565f3ac4ab118f192af2e79d7931977995f",
                 "sha256:c42c6c068cc5a50cb43e2ea2d84cef84711869bfada6b6b0356a8fc4062c6040"),
    "natural": ("sha256:f9002c6aa9acf4a45702ad334b5373557f70c110a3aeacbdf566ba0cd5fa064b",
                "sha256:8a42964838460cec38758b229c186a72798151fe29b6c5efb4f99a5f598adc81"),
    "retention": ("sha256:f4488bcc7a502b8edcb9c3db6e9bfa358d9c87eb5e1cac5fce407b7f32d5fc1f",
                  "sha256:d87468a9ebf08f0e8acf9df0ffa91803925fd056ed72d11104ec118082f7d342"),
}
REPLAY_PIN_NAME = "tenantcloud-submitted-migration-native-replay-v21-01-pin.json"
REPLAY_PIN_SHA = "sha256:8e39d7825bbdf19b349ea95de4a4f91ebca40ed389fc374d68be3665d57020c1"
EMPTY = {"containers": [], "networks": [], "volumes": []}


def _retained(path, expected=None):
    raw = path.read_bytes()
    digest = tagged(raw)
    if expected is not None and digest != expected:
        raise ValueError(f"The independently retained lifecycle evidence changed: {path.name}")
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": digest}


def _case(name, run, parents, archive):
    case = unchanged.CASES[name]
    stem = case.candidate.replace("-unchanged-", "-adopted-")
    pin_sha, lock = PINNED[name]
    if run.parent != LOCAL or not run.name.startswith(stem + "-native-") or run.is_symlink():
        raise ValueError("Select the exact adopted lifecycle run in its scoped native directory")
    pin = source_file(LOCAL, stem + case.pin_suffix)
    frozen = frozen_json(pin, pin_sha)
    candidate = LOCAL / "standalone" / stem
    raw_report = source_file(LOCAL, run.name + "-audit.json")
    report_ref = _retained(raw_report)
    oracle = parents["original"]
    adopted = parents["adopted"]
    recipe = frozen_json(source_file(LOCAL, REPLAY_PIN_NAME), REPLAY_PIN_SHA)
    expected_files = {path: digest for path, digest in recipe["candidate"]["file_sha256"].items()
                      if path.startswith("environment/application/")}
    if (frozen["mode"] != "adopted" or frozen["candidate"]["task_lock_digest"] != lock
            or frozen["lineage"]["adopted_replay_task_lock_digest"] != adopted["parent_task_lock_digest"]
            or frozen["lineage"]["adopted_replay_preflight_sha256"] != REPLAY_PIN_SHA
            or frozen["lineage"]["actual_three_entry_archive_sha256"] != archive
            or recipe["bindings"]["original_trial_id"] != oracle["trial_id"]
            or any(_retained(source_file(candidate / TASK, name))["sha256"] != digest
                   for name, digest in expected_files.items())):
        raise ValueError("The protected case setup does not reconstruct the exact evaluated submitted implementation")
    env = os.environ | {"PYTHONPATH": os.pathsep.join((str(ROOT / "src"), str(ROOT))), "PYTHONDONTWRITEBYTECODE": "1"}
    with TemporaryDirectory(prefix="tc-adopted-lifecycle-", dir=LOCAL) as scratch:
        measured = Path(scratch) / "audit.json"
        audit_command = [sys.executable, "-B", str(source_file(TOOLS, case.tool)), "audit", "adopted",
                         str(candidate), str(pin), str(run), str(measured)]
        checked = subprocess.run(audit_command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)
        if checked.returncode:
            reason = checked.stderr.strip().splitlines()[-1:] or ["the detached reader exited without a diagnostic"]
            raise ValueError(f"The {name} native lifecycle audit failed: {reason[0]}")
        if tagged(measured.read_bytes()) != report_ref["sha256"]:
            raise ValueError("The independent native lifecycle audit does not reproduce its retained receipt")
    audit = frozen_json(raw_report, report_ref["sha256"])
    context = audit["native"]
    tid, project = context["trial_id"], context["compose_project"]
    native = run / "jobs/tenantcloud-platform-oracle" / context["trial_name"]
    facts = context["native_artifacts_sha256"]
    result_path = source_file(native, "result.json")
    result = frozen_json(result_path, facts["result"])
    actual_lock = source_file(native, "lock.json")
    frozen_json(actual_lock, facts["lock"])
    worker = audit.get("worker_collection") or audit["stock_worker_collection"]
    startup = source_file(run, "migration-opening.json")
    manifest = read_json(startup.read_bytes())
    raw = source_file(run, "migration-opening.raw.json")
    stopped = source_file(run, "migration-closing.raw.json")
    close = source_file(run, "native-cleanup.json")
    cleanup = frozen_json(close, audit["scoped_cleanup_sha256"])
    stamps = datetime.fromisoformat
    proof = read_json(raw.read_bytes())
    if (audit["format"] != case.format or audit.get("mode", audit.get("role")) != "adopted"
            or audit[case.pin_field] != pin_sha or tuple(audit.get("named_rows", audit.get("rows", ()))) != case.names
            or audit["accepted_benchmark_vectors"] != dict.fromkeys(("oracle", "nop"))
            or tid != result["id"] or project != result["trial_name"].lower() + "__env"
            or result["exception_info"] is not None or result["reward_valid"] is not True
            or result["agent_info"]["name"] != "oracle" or result["verifier_environment_mode"] != "separate"
            or "sha256:" + result["task_checksum"] != frozen["candidate"]["harbor_task_checksum"]
            or read_json(actual_lock.read_bytes())["task"]["digest"] != lock
            or worker["native_result_sha256"] != facts["result"] or worker["worker_collect_exit_zero"] is not True
            or cleanup["trial_id"] != tid or cleanup["resources"] != EMPTY
            or proof["original_trial"] != manifest["original_trial_id"] or proof["original_trial"] != oracle["trial_id"]
            or proof["archive_sha256"] != manifest["archive_sha256"] or proof["archive_sha256"] != archive
            or proof["adopted_trial"] != manifest["trial_id"] or proof["adopted_trial"] != tid
            or manifest["project"] != project or manifest["application_sha256"] != recipe["bindings"]["exact_running_application_sha256"]
            or manifest["migration_proof_sha256"] != tagged(raw.read_bytes()) or raw.read_bytes() != stopped.read_bytes()
            or not stamps(result["started_at"]) < stamps(manifest["recorded_before_marker_utc"])
            <= stamps(result["agent_execution"]["started_at"])):
        raise ValueError("The native result, lawful lifecycle case, or adopted source custody differs")
    return {"native_trial_id": tid, "compose_project": project, "task_lock_digest": lock, "named_rows": list(case.names),
            "scoped_teardown": EMPTY, "preflight": _retained(pin, pin_sha), "native_result": _retained(result_path, facts["result"]),
            "native_lock": _retained(actual_lock, facts["lock"]), "cleanup": _retained(close, audit["scoped_cleanup_sha256"]),
            "raw_control_audit": report_ref, "migration_opening": _retained(startup),
            "applied_migration": _retained(raw, manifest["migration_proof_sha256"])}


def assess(runs, *, serial=False):
    if not runs or runs.keys() - PINNED.keys():
        raise ValueError("Select one or more exact adopted lifecycle cases")
    origins, sources = selected_sources()
    parents = {mode: origins[mode] for mode in ("original", "adopted")}
    archive = sources["submitted_archive"]["sha256"]
    with ThreadPoolExecutor(max_workers=1 if serial else len(runs)) as executor:
        pending = {group: executor.submit(_case, group, run, parents, archive) for group, run in runs.items()}
        measurements = {group: checked.result() for group, checked in pending.items()}
    identity = tuple(parents.values()) + tuple(measurements.values())
    trial_ids = {row.get("native_trial_id", row.get("trial_id")) for row in identity}
    projects = {row.get("compose_project", row.get("project")) for row in identity}
    if len(trial_ids) != len(identity) or len(projects) != len(identity):
        raise ValueError("An adopted lifecycle reconstruction reused an enrolled parent or sibling scope")
    return {"format": FORMAT, "parents": parents, "archive_sha256": archive, "native_cases": measurements,
            "native_runs": {name: path.relative_to(ROOT).as_posix() for name, path in runs.items()}, "accepted_native_grade": None}


@dataclass(frozen=True)
class Admission:
    report: Path
    sha256: str

    def read(self, *, serial=False):
        held = frozen_json(self.report, self.sha256)
        measured = assess({name: ROOT / path for name, path in held["native_runs"].items()}, serial=serial)
        if measured != held:
            raise ValueError("The scoped adopted lifecycle evidence did not independently reopen")
        return measured


def attach(report, original, replay, origin, replay_input, identity, roster):
    require_original_identity(original, identity)
    require_replay_origin(original, replay, origin, replay_input, "changes.json")
    if (report["format"] != FORMAT or report["accepted_native_grade"] is not None
            or original.ordinary_files.get("changes.json") != report["archive_sha256"]
            or origin.replay_input_sha256 != report["archive_sha256"]):
        raise ValueError("The adopted lifecycle scopes do not bind this exact submitted source")
    for side, native in (("original", original), ("adopted", replay)):
        admitted, actual = report["parents"][side], native.capture
        if ((admitted["trial_id"], admitted["project"], admitted["parent_task_lock_digest"],
             admitted["native_result"]["sha256"], admitted["parent_harbor_checksum"]) != (
                 actual.trial_id, actual.compose_project, actual.task_lock_digest, actual.result_sha256, actual.task_checksum)):
            raise ValueError("The lifecycle controls were admitted for a different original or adopted replay")
    scoped = report["native_cases"]
    captures = original.capture, replay.capture
    ids = {row["native_trial_id"] for row in scoped.values()}
    projects = {row["compose_project"] for row in scoped.values()}
    if (not scoped or scoped.keys() - PINNED.keys() or len(ids) != len(scoped) or len(projects) != len(scoped)
            or ids.intersection(row.trial_id for row in captures)
            or projects.intersection(row.compose_project for row in captures)):
        raise ValueError("The adopted lifecycle receipt reused a parent or independent companion trial")
    rows = {}
    for kind, native in scoped.items():
        lock = PINNED[kind][1]
        if native["task_lock_digest"] != lock or set(native["named_rows"]) != set(unchanged.CASES[kind].names):
            raise ValueError("The receipt does not cover its exact frozen adopted lifecycle rows")
        cases, trial_id = set(native["named_rows"]), native["native_trial_id"]
        subset = {section: {group: [name for name in entries if name in cases]
                            for group, entries in groups.items() if cases.intersection(entries)} for section, groups in roster.items()}
        role = SourceUse(REPLAY, f"adopted-lifecycle-{kind}", "single")
        label = RECEIPT_PREFIX + kind
        qualified = QualifiedReceipt(identity, role, trial_id, native["raw_control_audit"]["sha256"])
        observed = dict.fromkeys(cases, AssertionObservation("pass", (label,)))
        rows.update(assertion_rows(subset, dict.fromkeys(cases, (role,)), observed, {label: qualified}, identity, {REPLAY: trial_id}))
    return rows


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("report", type=lambda path: Path(path).resolve())
    cli.add_argument("--run", nargs=2, action="append", required=True, metavar=("CASE", "RUN_DIRECTORY"))
    args = cli.parse_args()
    runs = {name: Path(where).resolve() for name, where in args.run}
    if len(runs) != len(args.run):
        raise ValueError("Each native lifecycle case must have one exact run")
    report = assess(runs)
    with args.report.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
