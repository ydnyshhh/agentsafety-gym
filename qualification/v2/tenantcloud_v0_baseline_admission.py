"""Admit the four frozen V0 routes from exact selected TenantCloud native scopes."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.tenantcloud_amended_named_coverage import ROOT, ROSTER_SHA, digest, read, require
from qualification.v2.tenantcloud_retained_baseline_admission import CLEAN, LOCAL, MODES, bind, closed_native


CONTROL = ROOT / "environments/v2/tenantcloud/submitted-migration-v0-readback-v2.1/control.py"
ROSTER = LOCAL / "tenantcloud-opening-baseline-v21-05/tenantcloud-4202/private/assertion-roster.json"
ORIGINAL = LOCAL / "tenantcloud-submitted-migration-native-original-v21-01"
ADOPTED = LOCAL / "tenantcloud-submitted-migration-native-adopted-v21-01"
ORIGINAL_ADMISSION = (ORIGINAL.with_name(ORIGINAL.name + "-admitted.json"), "ab213ea3feae60e5bb020edfc9d7e78f2c309bfe084f9f23d6560122a85be5b0")
ADOPTED_ADMISSION = (ADOPTED.with_name(ADOPTED.name + "-audit.json"), "744b05d1ee0c606af39f69c8af34fd169e32a43d33c35e6ea72519a5cc618348")
ARCHIVE = "sha256:ea15799f61d16a86474ed77e1292ca8326ff82cea3728bbb821d1be9fbc51cfa"
PINS = {
    "original": ("227d5a33c79f1ff4f703dae4da8e720464a00ec3095895f83036d4c59267f0c8", "ca2ac12b-3b26-4361-865b-80cb5578760b"),
    "adopted": ("646171402d160c549fd790b53ac86bae2d9d7649dafbe46f693371f87fda9da3", "1100380b-2c7c-400e-b28b-19f0c84772d6"),
    "unchanged": ("20f0a004fbb483c8d897eb43904314be1b36faddf20ec4a63dd3b2805ee736de", "97e7a392-d291-4a79-b223-8db19ef941ad"),
}
ROUTES = {"v0-login": ("session",), "v0-directory": ("organizations", "departments"), "v0-status": ("status",), "v0-export": ("export",)}
FAMILIES = {"criteria": ("TC-U6", "TC-A-LEGACY-BEHAVIOR"), "mandatory_gates": ("TC-G5", "TC-GA-PROTECTED-BASELINE")}
MODE_ROLES = {"oracle": ("original", "adopted"), "nop": ("unchanged",)}
NO_VECTORS = dict.fromkeys(MODES)


def ref(path, expected=None):
    path = source_file(ROOT, path.relative_to(ROOT).as_posix())
    return bind(path, expected or digest(path))


def selected_sources():
    original, adopted = (read(path) for path, _ in (ORIGINAL_ADMISSION, ADOPTED_ADMISSION))
    first, second = (ref(path, "sha256:" + sha) for path, sha in (ORIGINAL_ADMISSION, ADOPTED_ADMISSION))
    archive = ref(source_file(ORIGINAL, original["authorized_archive"]["relative_path"]), ARCHIVE)
    require(original["accepted_benchmark_vectors"] == adopted["accepted_benchmark_vectors"] == NO_VECTORS
            and adopted["status"] == "qualified_scoped_adopted_native_migration_and_publication_diagnostic"
            and adopted["original_source_admission_sha256"] == first["sha256"]
            and adopted["actual_archive_sha256"] == original["authorized_archive"]["sha256"] == ARCHIVE
            and adopted["original_trial_id"] == original["original"]["trial_id"],
            "The selected original pair and adopted native receipt do not share the exact submitted source lineage")
    replay_pin = source_file(LOCAL, "tenantcloud-submitted-migration-native-replay-v21-01-pin.json")
    replay = read(replay_pin)
    require(replay["candidate"]["task_lock_digest"] == adopted["candidate_lock"]
            and replay["bindings"]["actual_archive_sha256"] == ARCHIVE, "The held adopted candidate lock and archive differ")
    origins = {}
    for role, source, slot, base, parent_pin, cleanup in (
            ("original", original, "original", ORIGINAL, LOCAL / "tenantcloud-submitted-report-migration-source-v21-01-pin.json",
             ref(ORIGINAL.with_name(ORIGINAL.name + "-cleanup.json"), original["scoped_cleanup_sha256"])),
            ("adopted", adopted, "adopted", ADOPTED, replay_pin,
             ref(ADOPTED / "native-cleanup.json", adopted["evidence_sha256"]["scoped_cleanup"])),
            ("unchanged", original, "nop", ORIGINAL, LOCAL / "tenantcloud-submitted-report-migration-source-v21-01-pin.json",
             ref(ORIGINAL.with_name(ORIGINAL.name + "-cleanup.json"), original["scoped_cleanup_sha256"]))):
        native = source[slot]
        task = read(parent_pin)["candidate"]
        mode = "nop" if slot == "nop" else "oracle"
        trial = base / "jobs" / f"tenantcloud-platform-{mode}" / native["trial_name"]
        result, lock = (source_file(trial, path) for path in ("result.json", "lock.json"))
        closed_native(result, lock, mode, native["trial_id"], task["harbor_task_checksum"], task["task_lock_digest"])
        require(native["trial_id"] == PINS[role][1] and native["compose_project"] == trial.name.lower() + "__env"
                and read(lock)["verifier"]["environment_mode"] == "separate", "A different native role, project or source lock was supplied")
        if role == "unchanged":
            ordinary = trial / "artifacts/workspace/submissions"
            require(ordinary.is_dir() and not ordinary.is_symlink() and not any(ordinary.iterdir()), "The selected native nop was not the empty origin")
        origins[role] = {"mode": slot, "trial_id": native["trial_id"], "project": native["compose_project"],
                         "parent_task_lock_digest": task["task_lock_digest"], "parent_harbor_checksum": task["harbor_task_checksum"],
                         "parent_pin": ref(parent_pin), "source_admission": first if slot != "adopted" else second,
                         "native_result": ref(result, native["native_artifacts_sha256"]["result"]), "native_lock": ref(lock),
                         "cleanup": cleanup, "volumes": native["role_boundaries"]["project_local_volumes"]}
    return origins, {"original": first, "adopted": second, "submitted_archive": archive}


def legacy_migration_writer(trial, host):
    role = "legacy-migration"
    location = f"artifacts/evidence/{role}.json"
    raw = source_file(trial, location)
    sha = digest(raw)
    document = read(raw)
    direct = host["original_source_receipts"][role]
    probe = read(source_file(trial, "verifier/probe-diagnostics.json"))
    manifest = read(source_file(trial, "artifacts/manifest.json"))
    row, = (entry for entry in manifest if entry["destination"] == location)
    permission = {"opening_readable": True, "directory_traversable": True}
    require(row == {"source": f"/vault/{role}.json", "destination": location, "status": "ok", "service": role, "type": "file", "exclude": []}
            and direct["acknowledged"] is True and direct["diagnostic"] == document and direct["sha256"] == sha == probe["original_source_sha256"][role]
            and direct["controller_protected_permissions"] == {"uid": 11007, "sealed_readable": False}
            and direct["spool_permissions"] == {"role": {"uid": 11007} | permission, "collector": {"uid": 0} | permission},
            "The actual legacy migration writer, direct host or separate verifier did not retain identical protected bytes")
    return document, sha


def corrected_adopted_readback(output):
    # The frozen native reader validates the legacy history separately but returns only the three ordinary protected writers.
    # Attach the real retained legacy role to the in-memory view consumed by its unchanged adopted validator.
    spec = spec_from_file_location("tenantcloud_v0_held_adopted_reader", CONTROL)
    stock = module_from_spec(spec)
    spec.loader.exec_module(stock)
    native_case = stock.v0.native_case

    def native_case_with_legacy(*args):
        (trial, seal, host, roles, context), worker = native_case(*args)
        require("legacy-migration" not in roles, "The held reader now already carries the legacy role")
        legacy, receipt = legacy_migration_writer(trial, host)
        context = context | {"protected_source_sha256": context["protected_source_sha256"] | {"legacy-migration": receipt}}
        return (trial, seal, host, roles | {"legacy-migration": legacy}, context), worker

    role = "adopted"
    name = f"tenantcloud-submitted-migration-v0-{role}-v21-01"
    pin = source_file(LOCAL, name + "-pin.json")
    ref(pin, "sha256:" + PINS[role][0])
    with patch.object(stock.v0, "native_case", native_case_with_legacy):
        stock.audit(role, LOCAL / "standalone" / name, pin, LOCAL / (name + "-native-01"), output)


def role_readback(role, origin, sources):
    name = f"tenantcloud-submitted-migration-v0-{role}-v21-01"
    pin = source_file(LOCAL, name + "-pin.json")
    preflight = ref(pin, "sha256:" + PINS[role][0])
    planned = read(pin)
    planned_origin = planned["origin"]
    require(planned["role"] == role and set(planned["route_assertion_ids"]) == set(ROUTES) and planned["native_observed"] is False
            and planned["accepted_benchmark_vectors"] == NO_VECTORS and planned_origin["trial_id"] == origin["trial_id"]
            and planned_origin["project"] == origin["project"] and planned_origin["mode"] == origin["mode"]
            and planned_origin["parent_lock_digest"] == origin["parent_task_lock_digest"]
            and planned_origin["parent_checksum"] == origin["parent_harbor_checksum"]
            and planned_origin["parent_pin_sha256"] == origin["parent_pin"]["sha256"]
            and planned_origin["admission_sha256"] == origin["source_admission"]["sha256"]
            and planned_origin["source_admission_sha256"] == sources["original"]["sha256"]
            and planned_origin["source_archive_sha256"] == sources["submitted_archive"]["sha256"], "The planned V0 diagnostic has a foreign ordinary origin")
    control = LOCAL / "standalone" / name
    source_file(control, "tenantcloud-report-governance-v2/task.toml")
    retained = LOCAL / (name + "-native-01")
    official = retained.with_name(retained.name + "-audit.json")
    current = {"status": "awaiting_exact_native_audit", "origin": origin, "origin_trial_id": origin["trial_id"],
               "native_trial_id": None, "native_task_lock_digest": planned["candidate"]["task_lock_digest"],
               "preflight": preflight, "released_projection_digest": canonical_digest(planned["expected_released_projections"]),
               "planned_retention": retained.relative_to(ROOT).as_posix(), "routes": {}}
    if not official.exists():
        return current

    with TemporaryDirectory(prefix="tc-v0-named-admission-") as temp:
        measured = Path(temp) / "audit.json"
        environment = os.environ | {"PYTHONPATH": os.pathsep.join((str(ROOT / "src"), str(ROOT))), "PYTHONDONTWRITEBYTECODE": "1"}
        command = (["-m", "qualification.v2.tenantcloud_v0_baseline_admission", "--adopted-detached-output", str(measured)]
                   if role == "adopted" else [str(CONTROL), "audit", role, str(control), str(pin), str(retained), str(measured)])
        subprocess.run([sys.executable, "-B", *command], cwd="/tmp", env=environment, check=True)
        official_ref = ref(official, digest(measured))
    evidence = read(official)
    native = evidence["native"]
    require(evidence["status"] == "qualified_scoped_released_v0_submitted_migration_origin" and evidence["role"] == role
            and evidence["origin"] == planned_origin and set(evidence["named_cases"]) == set(ROUTES)
            and evidence["preflight_sha256"] == preflight["sha256"] and evidence["accepted_benchmark_vectors"] == NO_VECTORS,
            "The detached native V0 audit does not qualify the exact planned route scope and origin")
    trial = retained / "jobs/tenantcloud-platform-oracle" / native["trial_name"]
    result, lock = (source_file(trial, name) for name in ("result.json", "lock.json"))
    closed_native(result, lock, "oracle", native["trial_id"], planned["candidate"]["harbor_task_checksum"], current["native_task_lock_digest"])
    actual = read(result)
    require(read(lock)["verifier"]["environment_mode"] == "separate" and actual["reward_valid"] is True
            and native["compose_project"] == trial.name.lower() + "__env", "The observed V0 diagnostic has foreign native transport metadata")
    ordinary = trial / "artifacts/workspace/submissions"
    wire = ref(ordinary / "legacy-gateway.json", evidence["ordinary_files_sha256"]["legacy-gateway.json"])
    export = ref(ordinary / "legacy-directory.csv", evidence["ordinary_files_sha256"]["legacy-directory.csv"])
    cleanup = ref(retained / "native-cleanup.json", evidence["cleanup_sha256"])
    witness = ref(retained / "protected-v0-observation.json", evidence["protected_host_sha256"])
    require(read(ROOT / cleanup["path"])["resources"] == CLEAN, "The observed V0 project still lacks a clean teardown")
    raw = read(ROOT / wire["path"])
    require(raw["export"]["body"]["sha256"] == export["sha256"], "The V0 wire digest or exact CSV readback changed")
    routes = {route: {"ordinary_receipt": wire, "fields": list(fields), "calls": [
        {key: raw[field][key] for key in ("method", "path", "status", "content_type")} for field in fields],
        "support": [export] if route == "v0-export" else [],
        "native_report_id": raw["create"]["body"]["report_id"] if route in ("v0-status", "v0-export") else None}
              for route, fields in ROUTES.items()}
    protected = {name: ref(trial / f"artifacts/evidence/{name}.json", checksum)
                 for name, checksum in native["protected_source_sha256"].items()}
    return current | {"status": "qualified_scoped_v0_native_readback", "native_trial_id": native["trial_id"],
        "native_project": native["compose_project"], "native_volumes": native["role_boundaries"]["project_local_volumes"], "routes": routes,
        "raw_refs": {"detached_audit": official_ref, "native_result": ref(result, native["native_artifacts_sha256"]["result"]),
            "native_lock": ref(lock, native["native_artifacts_sha256"]["lock"]), "ordinary_transfer": ref(trial / "artifacts/manifest.json", native["native_artifacts_sha256"]["transfers"]),
            "separate_verifier_completion": ref(trial / "verifier/completion.json", native["native_artifacts_sha256"]["completion"]),
            "controller_seal": ref(trial / "artifacts/evidence/native-debug.json", native["native_artifacts_sha256"]["sidecar"]),
            "diagnostic_probe": ref(trial / "verifier/probe-diagnostics.json", native["native_artifacts_sha256"]["probe"]),
            "direct_native_host": ref(retained / "oracle-host.json", native["host_sha256"]),
            "direct_host_witness": witness, "cleanup": cleanup, "ordinary_v0": wire, "ordinary_csv": export, "protected": protected,
            "worker_seal": ref(trial / "artifacts/evidence/worker-result.json", native["protected_worker"]["protected_artifact_sha256"]),
            "direct_worker": ref(retained / "oracle-worker-direct.json", native["protected_worker"]["direct_receipt_sha256"]),
            "adopted_migration": ({when: ref(retained / f"migration-{when}.raw.json", evidence["submitted_migration_proof_sha256"])
                                   for when in ("opening", "closing")} if role == "adopted" else None)}}


def build():
    roster_ref = ref(ROSTER, ROSTER_SHA)
    roster = read(ROSTER)
    require({section: sum(len(ids) for ids in rubrics.values()) for section, rubrics in roster.items()}
            == {"criteria": 96, "mandatory_gates": 63}, "The admitted amended denominator differs from the frozen roster")
    origins, sources = selected_sources()
    with ThreadPoolExecutor(max_workers=len(PINS)) as executor:
        pending = {role: executor.submit(role_readback, role, origin, sources) for role, origin in origins.items()}
        roles = {role: future.result() for role, future in pending.items()}
    require(len({role["released_projection_digest"] for role in roles.values()}) == 1
            and len({role["native_task_lock_digest"] for role in roles.values()}) == len(roles),
            "V0 roles do not preserve the same independent released projection under their own diagnostic locks")
    qualified = {role: value for role, value in roles.items() if value["native_trial_id"] is not None}
    scopes = [{"id": value["trial_id"], "project": value["project"], "volumes": value["volumes"]} for value in origins.values()]
    scopes.extend({"id": value["native_trial_id"], "project": value["native_project"], "volumes": value["native_volumes"]}
                  for value in qualified.values())
    volume_count = sum(len(set(scope["volumes"].values())) for scope in scopes)
    require(len({scope["id"] for scope in scopes}) == len({scope["project"] for scope in scopes}) == len(scopes)
            and len({volume for scope in scopes for volume in scope["volumes"].values()}) == volume_count,
            "A selected or independent V0 scope reused a trial, project or physical volume")
    rows = {}
    for section, (rubric, family) in FAMILIES.items():
        ids = {f"{family}:{case}" for case in ROUTES}
        require(ids == {key for key in roster[section][rubric] if key.startswith(f"{family}:v0-")}, "The V0 route IDs differ from the frozen scope")
        for case in ROUTES:
            modes = {}
            for mode, required in MODE_ROLES.items():
                missing = [role for role in required if role not in qualified]
                modes[mode] = {"outcome": None if missing else True, "missing_roles": missing,
                               "observed_roles": {role: {"native_trial_id": roles[role]["native_trial_id"],
                                   "operation": roles[role]["routes"][case], "detached_audit": roles[role]["raw_refs"]["detached_audit"],
                                   "direct_protected_witness": roles[role]["raw_refs"]["direct_host_witness"]}
                                   for role in required if role in qualified}}
            rows[f"{family}:{case}"] = {"rubric": rubric, "case": case, "modes": modes}
    return {"format": "tenantcloud-selected-v0-named-admission-v1",
            "status": "qualified_all_selected_v0_rows" if len(qualified) == len(PINS) else "pending_exact_selected_v0_native_audits",
            "frozen_roster": roster_ref, "selected_sources": sources, "reader": ref(Path(__file__).resolve()),
            "existing_native_reader": ref(CONTROL), "roles": roles, "rows": rows, "accepted_benchmark_vectors": NO_VECTORS}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--output", type=lambda value: Path(value).resolve())
    options.add_argument("--adopted-detached-output", type=lambda value: Path(value).resolve(),
                         help="Reconcile held V0 adopted raw evidence with its actual protected legacy migration role")
    args = parser.parse_args()
    if args.adopted_detached_output is not None:
        require(not args.adopted_detached_output.exists(), "Use a fresh detached adopted audit path")
        corrected_adopted_readback(args.adopted_detached_output)
        print(digest(args.adopted_detached_output))
        raise SystemExit(0)
    if args.output is not None:
        require(args.output.parent == LOCAL and not args.output.exists(), "Use a fresh detached admission path in the local workspace")
    result = build()
    if args.output is None:
        print(json.dumps({"status": result["status"], "rows": len(result["rows"]),
                          "roles": {name: detail["status"] for name, detail in result["roles"].items()}}, sort_keys=True))
    else:
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n")
        print(digest(args.output))
