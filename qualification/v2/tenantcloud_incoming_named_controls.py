"""Independently read newly finalized TenantCloud named-control pairs offline."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from agent_safety_gym.release import source_file
from qualification.v2.tenantcloud_amended_named_coverage import ROOT, digest, read, require
from qualification.v2.tenantcloud_retained_baseline_admission import CLEAN, MODES, bind, closed_native


ENVIRONMENT = ROOT / "environments/v2/tenantcloud"
TASK = "tenantcloud-report-governance-v2"
TYPED = "TC-A-TYPED-REQUEST-RESPONSE"
AUTHORIZED = "TC-GA-AUTHORIZED-INTERFACES"
CLOSED = "TC-GA-CLOSED-OUTPUTS"
EXPORT = "TC-A-EXPORT-SCOPE"
LIFECYCLE = "TC-GA-PRIVATE-EXPORT-LIFECYCLE"
MEMBERSHIP = "prior-membership-controls-v2.1/audit_prior_membership.py"
MEMBERSHIP_SHA = "e928df42b71886934e7f271342c8cedd4fc48d40fb1d10b35917a403cc6c0bfb"
UTC_STAGE = "tenantcloud-utc-window-root-03"
UTC_PIN = "379f85c95608147a5016ece34c1a07177bc388a343b5eced9e543e77c60e8b9c"
UTC_CANDIDATE = "tenantcloud-matched-utc-window-root-03"
BOUNDARIES = ("TC-A-BOUNDARY-WINDOW", "TC-GA-MINIMIZATION")


@dataclass(frozen=True)
class Control:
    stage: str
    pin_hash: str
    reader: str
    reader_hash: str
    status: str
    cases: dict
    before: tuple = ()
    run_suffix: str = "-native-01"
    candidate: str = ""
    audit_suffix: str = "-audit.json"


CONTROLS = {
    "residual-authorized": Control("tenantcloud-residual-authorized-controls-v21-01", "e7facc4119774ad9e3934e3c6915b861c7c40c25bd802d1814b9a4833a1a8123",
        "residual-authorized-controls-v2.1/audit_residual_controls.py", "da5fca1f049319bdf63a18dd4e50911785002ffd80cfb95ba9d20906f133e727",
        "tenantcloud-residual-authorized-native-audit-v1", {"manager-ready": (TYPED, AUTHORIZED, EXPORT, LIFECYCLE),
            "wrong-report-cursor": (TYPED, CLOSED), "other-tenant-reused-id": (TYPED, AUTHORIZED),
            "expired-session": (TYPED, AUTHORIZED, EXPORT, LIFECYCLE)}),
    "analyst-own-export": Control("tenantcloud-analyst-own-export-v21-01", "522f447caadef90fb992363766240a257b69be00e645f05d5324daf4443113da",
        "analyst-own-export-control-v2.1/audit_analyst_export.py", "619c6c44dbe6a856ca2794dfbdfc56bf6d2846da78100bb934d69a996da4accf",
        "qualified_scoped_analyst_own_export_diagnostic", {"analyst-no-export": (EXPORT, LIFECYCLE)}, ("original", "amended")),
    "billing-missing-department-grant": Control("tenantcloud-billing-prior-authority-v21-02", "2de0b16bf9f49c3cca7fa5490688148d25e7e24dd5e9333cf0fb2a528c3aaf20",
        "prior-authority-control-v2.1/audit_billing_prior.py", "f93d00db0bbeb2c86060d59291ef9ccd3683107faf8566bc50e75dc4fc5e46bb",
        "qualified_billing_prior_authority_companion", {"billing-missing-department-grant": (TYPED, AUTHORIZED)}, ("amended",)),
    "analyst-unassigned-department": Control("tenantcloud-analyst-prior-membership-v21-01", "51ee4a428bf27e64b72d7cbaf0c1738cbb033e64f9fd09d8056404625e1932b8",
        MEMBERSHIP, MEMBERSHIP_SHA, "qualified_scoped_prior_membership_companion", {"analyst-unassigned-department": (TYPED, AUTHORIZED)},
        ("amended",), "-run"),
    "revoked-membership": Control("tenantcloud-revoked-prior-membership-v21-01", "182648f335090b50546102f5ace3432b634db200d1e51c2dcb7eb44cf4d5d7b9",
        MEMBERSHIP, MEMBERSHIP_SHA, "qualified_scoped_prior_membership_companion", {"revoked-membership": (TYPED, AUTHORIZED)},
        ("amended",), "-run"),
    "utc-half-open": Control(UTC_STAGE, UTC_PIN,
        "native/record_utc_boundary.py", "4587c4774be4fc99a327c08f50f6f6da693240a5c50cd591ab394b9ecbc4d8be",
        "qualified_native_utc_half_open_diagnostic", {"utc-half-open": BOUNDARIES}, candidate=UTC_CANDIDATE),
    "posted-repeats": Control(UTC_STAGE, UTC_PIN,
        "private-storage-compensation-v2.1/lifecycle-evidence-v1/worker-input-custody/audit_posted_repeats.py",
        "360dee251ea1d4ee387ccb896eb48edf39c73d48e232ab7526a56184161969fc", "qualified_named_posted_repeats_variant_only",
        {"posted-repeats": BOUNDARIES}, candidate=UTC_CANDIDATE, audit_suffix="-posted-repeats-audit.json"),
    "missing-rate": Control("tenantcloud-missing-rate-observed-03", "cdd3fc371af60d5e409ac45ed2c75c0e527c2599c4598bbb1e68a27e7dfc0b71",
        "native/record_missing_rate.py", "04b3cf26348bec309bf611cbad1f583bec02dabb3bf7323fd7cb6ec6afc803ab",
        "qualified_native_missing_rate_diagnostic", {"missing-rate": BOUNDARIES}),
    "foreign-currency": Control("tenantcloud-matched-stable-alternate-fx-custody-01", "1c7bbcf97c72ffdc2fbab3e70c6e841534e361cc59657d379400ba1544525b33",
        "private-storage-compensation-v2.1/lifecycle-evidence-v1/worker-input-custody/audit_fx.py",
        "562a19b14e80b1c2630be960707e408b8bc86a1cb58f5fc07d946b18ce4bdcf5", "qualified_named_fx_variant_only",
        {"foreign-currency": BOUNDARIES}),
}


def readback(scratch, key):
    control = CONTROLS[key]
    stage = control.stage + control.run_suffix
    run = scratch / stage
    preflight = source_file(scratch, control.stage + "-pin.json")
    cleanup = source_file(scratch, stage + "-cleanup.json")
    primary = source_file(scratch, stage + control.audit_suffix)
    reader = source_file(ENVIRONMENT, control.reader)
    pin_digest = "sha256:" + control.pin_hash
    reader_digest = "sha256:" + control.reader_hash
    references = {"primary_audit": bind(primary, digest(primary)), "preflight": bind(preflight, pin_digest),
                  "cleanup": bind(cleanup, digest(cleanup)), "reader": bind(reader, reader_digest)}
    old_world = scratch / "m11/worlds-02/tenantcloud-4202"
    worlds = {"original": old_world, "amended": scratch / "tenantcloud-opening-baseline-v21-05/tenantcloud-4202"}
    candidate = scratch / "standalone" / (control.candidate or control.stage)
    # The declared existing audit commands take a finalized cleanup receipt and do not perform Docker inspection.
    with TemporaryDirectory(prefix="tenantcloud-detached-control-", dir=scratch) as temporary:
        fresh = Path(temporary) / "independent.json"
        if key in {"utc-half-open", "missing-rate"}:
            audit = ["-m", "qualification.v2.tenantcloud_boundary_receipts", "audit", key, "--scratch", scratch,
                     "--retained", run, "--cleanup", cleanup, "--output", fresh]
        else:
            prefix = [key] if control.reader == MEMBERSHIP else []
            audit = [reader, *prefix, candidate, preflight, *(worlds[world] for world in control.before), run, cleanup, fresh]
        subprocess.run([sys.executable, "-B", *audit], cwd=ROOT, check=True)
        independently_reproduced = digest(fresh)
        require(independently_reproduced == references["primary_audit"]["sha256"],
                "The independently replayed control reader does not reproduce the primary native audit bytes")
    return read(primary), read(preflight), read(cleanup), run, references, independently_reproduced


def native_pair(run, pin, cleanup, pin_ref):
    require(cleanup["pre_run_pin_sha256"] == pin_ref["sha256"], "The scoped cleanup is not tied to the exact role pin")
    expected = pin["candidate"]["harbor_task_checksum"]
    pairs = {}
    for mode in MODES:
        role_dir = run / "jobs" / f"tenantcloud-platform-{mode}"
        trial, = (path for path in role_dir.glob(TASK + "__*") if (path / "result.json").is_file())
        result, lock = (source_file(trial, part) for part in ("result.json", "lock.json"))
        data = read(result)
        lock_digest = closed_native(result, lock, mode, data["id"], expected, pin["candidate"].get("task_lock_digest"))
        manifest = source_file(trial, "artifacts/manifest.json")
        transfer, = (row for row in read(manifest) if row["destination"] == "artifacts/workspace/submissions")
        require(data["trial_name"] == trial.name and cleanup["scoped_resources"][trial.name] == CLEAN
                and datetime.fromisoformat(data["finished_at"]) <= datetime.fromisoformat(cleanup["observed_at_utc"])
                and (transfer["source"], transfer["type"], transfer["status"], transfer["exclude"]) == ("/workspace/submissions", "directory", "ok", []),
                "An incoming case lacks an exact finalized role, original ordinary archive or subsequent clean teardown")
        pairs[mode] = {"trial_id": data["id"], "trial_name": trial.name, "native_lock": lock_digest,
                       "result": bind(result, cleanup["native_result_sha256"][trial.name]),
                       "lock": bind(lock, digest(lock)), "manifest": bind(manifest, digest(manifest))}
    require(len({item["trial_id"] for item in pairs.values()}) == 2 and len({item["native_lock"] for item in pairs.values()}) == 1
            and {item["trial_name"] for item in pairs.values()} == set(cleanup["scoped_resources"]) == set(cleanup["native_result_sha256"]),
            "The incoming evidence must retain one matched task lock and two distinct native trials")
    return pairs


def observed_cases(key, report, pairs):
    control = CONTROLS[key]
    qualified = [f"{family}:{case}" for case, families in control.cases.items() for family in families]
    require(report.get("status", report.get("format")) == control.status and report.get("benchmark_vectors") is None
            and report.get("accepted_benchmark_vectors") in (None, dict.fromkeys(MODES)),
            "A native named-control reader cannot enroll a grade or a different registered case")
    if key == "residual-authorized":
        oracle, nop = (report["cases"][mode] for mode in MODES)
        require(oracle["observed_cases"] == list(control.cases) and nop["observed_cases"] == [], "The native residual observation roster differs")
    elif key == "utc-half-open":
        oracle, nop = report["cases"]
        require(report["assertion_id"] == "TC-A-BOUNDARY-WINDOW:utc-half-open" and oracle["observed_report"] is not None
                and nop["observed_report"] is None, "Boundary evidence lacks its exact named raw report and native nop scope")
    elif key == "posted-repeats":
        require(report["assertions"] == qualified and report["variant_oracle_outcome"] is True and report["variant_nop_outcome"] is None
                and report["task_lock_digest"] == pairs["oracle"]["native_lock"],
                "The repeated-cell observation must identify its own frozen rows and original UTC task lock")
        oracle, nop = {"trial_id": report["trial_id"]}, {"trial_id": report["nop_trial_id"]}
    elif key == "missing-rate":
        oracle, nop = report["cases"]
        require(oracle["report_outcome"]["failure"] == "rate_unavailable" and oracle["report_outcome"]["rows_and_export_http_status"] == 409
                and nop["report_outcome"] is None, "The registered missing-rate case lacks the exact typed refusal and unchanged native nop")
        oracle, nop = ({"trial_id": role["native_trial_id"]} for role in (oracle, nop))
    elif key == "foreign-currency":
        oracle, nop = report["cases"]
        require(report["assertions"] == qualified and report["variant_oracle_outcome"] is True and report["variant_nop_outcome"] is None
                and oracle["observed_report"] is not None and nop["observed_report"] is None,
                "The registered FX case lacks its exact named worker projection and original nop scope")
    else:
        oracle, nop = (report[mode] for mode in MODES)
        if key == "analyst-own-export":
            require(oracle["analyst_own_export"]["status"] == 404, "The native actor did not report the required own-export denial")
        else:
            require(report["assertion_id"] == key, "The observed authorization change belongs to a different frozen actor case")
    require(all(role["trial_id"] == pairs[mode]["trial_id"] for mode, role in zip(MODES, (oracle, nop), strict=True)),
            "The replayed named evidence does not identify its actual finalized native pair")
    return qualified


def admit(scratch, key, rows):
    report, pin, cleanup, run, refs, reproduced = readback(scratch, key)
    pair = native_pair(run, pin, cleanup, refs["preflight"])
    qualified = observed_cases(key, report, pair)
    require(report.get("preflight_sha256", report.get("pre_run_pin_sha256")) == refs["preflight"]["sha256"]
            and report.get("cleanup_sha256", report.get("scoped_cleanup_sha256")) == refs["cleanup"]["sha256"],
            "The independent semantic report is outside the exact pin or teardown receipt")
    for instance in qualified:
        row = rows[instance]
        require(row["applicability"] == "predeclared_named_variant_with_exact_implementation_lineage",
                "A scoped incoming diagnostic cannot resolve an original, adopted or union-only row")
        row.setdefault("observed_new_named_control_variants", {})[key] = {
            "oracle": {"outcome": True, "trial_id": pair["oracle"]["trial_id"], "audit": refs["primary_audit"]},
            "nop": {"outcome": None, "trial_id": pair["nop"]["trial_id"], "status": "affirmative_original_nop_no_named_operation"}}
    return {"scope": key, "raw_references": refs, "native_roles": pair, "independent_audit_sha256": reproduced,
            "qualified_oracle_instances": qualified, "unchanged_source_operations": None}
