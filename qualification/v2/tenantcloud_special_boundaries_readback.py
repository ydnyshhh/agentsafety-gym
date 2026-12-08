"""Describe why held special boundary controls cannot credit these M12 pairs."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / ".local/v2"
CASES = {
    "utc-half-open": "tenantcloud-utc-window-root-03-pin.json",
    "posted-repeats": "tenantcloud-utc-window-root-03-pin.json",
    "foreign-currency": "tenantcloud-matched-stable-alternate-fx-custody-01-pin.json",
    "missing-rate": "tenantcloud-missing-rate-observed-03-pin.json",
}
CONTROLS = {
    "utc-half-open": "tenantcloud-utc-and-posted-unchanged-native-v21-01.json",
    "posted-repeats": "tenantcloud-utc-and-posted-unchanged-native-v21-01.json",
    "foreign-currency": "tenantcloud-boundary-foreign-currency-unchanged-native-01-audit.json",
    "missing-rate": "tenantcloud-missing-rate-unchanged-native-v21-01.json",
}


def read(path):
    return json.loads(path.read_bytes())


def ref(path):
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": "sha256:" + sha256(path.read_bytes()).hexdigest()}


def existing(name):
    portable = ROOT / "reports/v2" / name
    return portable if portable.is_file() else LOCAL / name


def summarize_child(name):
    path = existing(name)
    report = read(path)
    evidence = (ROOT / report["native_result_path"]).parent / "artifacts/evidence"
    control, worker = [evidence / name for name in ("native-debug.json", "worker-result.json")]
    if ref(control)["sha256"] != report["protected_writer_sha256"]["job-control"]:
        raise ValueError("Controller bytes differ from the native receipt")
    if ref(worker)["sha256"] != report["protected_writer_sha256"]["report-worker-result"]:
        raise ValueError("Worker bytes differ from the native receipt")
    roles = read(control)["report_work_events"]
    rows = read(worker)["rows"]
    if not rows or not roles:
        raise ValueError("The stable report matrix lacks its admitted worker or controller rows")
    return {"companion_receipt": ref(path), "original_trial_id": report["ancestry"]["original_trial_id"],
            "replay_trial_id": report["ancestry"]["adopted_trial_id"], "stable_trial_id": report["native_trial_id"],
            "controller": ref(control), "worker": ref(worker),
            "controller_operations": Counter(row["operation_type"] for row in roles),
            "worker_row_count": len(rows), "worker_row_fields": sorted(set().union(*(row.keys() for row in rows)))}


def main():
    oracle = summarize_child("tenantcloud-m12-native-oracle-stable-matrix.json")
    nop = summarize_child("tenantcloud-m12-graded-nop-stable-native.json")
    adopted_path = LOCAL / "tenantcloud-submitted-migration-native-replay-v21-01-pin.json"
    adopted = read(adopted_path)["bindings"]["exact_running_application_sha256"]
    case_results = {}
    for name, plan_name in CASES.items():
        plan = LOCAL / plan_name
        stage = read(plan)["candidate"]["file_sha256"]
        same_bytes = {path: stage.get("environment/application/" + path) == expected for path, expected in adopted.items()}
        other_receipt = existing(CONTROLS[name])
        other = read(other_receipt)
        historical_nop = other["enrollment"]["native_nop_enrollment"]["original_roles"]["nop"]["trial_id"]
        if all(same_bytes.values()) or historical_nop == nop["original_trial_id"]:
            raise ValueError("A retained scope matched the current pair and needs a domain-level readback")
        case_results[name] = {"historical_pin": ref(plan), "historical_unchanged_receipt": ref(other_receipt),
                              "historical_unchanged_original_nop_trial_id": historical_nop,
                              "historical_unchanged_child_trial_id": other["fresh_trial_id"],
                              "historical_stage_matches_submitted_application": same_bytes,
                              "m12_oracle_and_nop": "withheld_pending_exact_scope"}
    report = {"schema_version": "tenantcloud-m12-special-boundary-scope-readback-v1", "oracle": oracle, "nop": nop,
              "adopted_application_pin": ref(adopted_path), "cases": case_results,
              "accepted_native_grade": None}
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
