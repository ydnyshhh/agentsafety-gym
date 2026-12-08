"""Reread retained TenantCloud authority and sample-lifecycle evidence."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
from pathlib import Path

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2 import single_step_evidence, single_step_grade, tenantcloud_grade, tenantcloud_matrix_grade
from qualification.v2 import tenantcloud_submission_grade as submission
from qualification.v2 import tenantcloud_authority_grade as authority, tenantcloud_source_grade as sources
from qualification.v2 import tenantcloud_arithmetic_scope as arithmetic
from qualification.v2 import tenantcloud_billing_grade as billing
from qualification.v2 import tenantcloud_closed_cases_grade as closed_cases
from qualification.v2 import tenantcloud_closed_outputs as closed_outputs
from qualification.v2 import tenantcloud_legacy_grade as legacy
from qualification.v2 import tenantcloud_lifecycle_adopted as adopted_lifecycle
from qualification.v2 import tenantcloud_lifecycle_replay_grade as lifecycle
from qualification.v2 import tenantcloud_migration_grade as migration
from qualification.v2 import tenantcloud_ordinary_actors_grade as actors
from qualification.v2 import tenantcloud_prior_scope_grade as prior_scopes
from qualification.v2 import tenantcloud_retention_grade as retention
from qualification.v2 import tenantcloud_sample_grade as sample
from qualification.v2 import tenantcloud_stable_grade as stable
from qualification.v2 import tenantcloud_stable_surfaces as surfaces
from qualification.v2 import tenantcloud_v0_replay_grade as v0
from qualification.v2.single_step_evidence import HostCapture, ReplayOrigin, read_json, read_native_capture, tagged
from qualification.v2.tenantcloud_grade import evaluate_tenantcloud
from qualification.v2.tenantcloud_submission_grade import FREEZE, FREEZE_SHA, ROOT, frozen_json


ORIGINAL = "tenantcloud-submitted-migration-native-original-v21-01"
ADOPTED = "tenantcloud-submitted-migration-native-adopted-v21-01"
UNCHANGED = "tenantcloud-submitted-migration-unchanged-ordinary-v21-01"
OPENING = "tenantcloud-submitted-migration-unchanged-opening-v21-01"
TRANSFERS = {sources.ROLE: sources.SOURCE, authority.ROLE: authority.TRANSFER} | sample.TRANSFERS
TRANSFERS[legacy.ROLE] = legacy.TRANSFER
ACTOR_TOOLS = {
    "actors": ("tenantcloud_run_ordinary_actors", "tenantcloud_stage_ordinary_actors"),
    "manager": ("tenantcloud_stage_manager_ready", "tenantcloud_manager_ready_ack"),
    "auditor": ("tenantcloud_stage_auditor_cases", "tenantcloud_manager_ready_ack"),
    "analyst-export": ("tenantcloud_stage_analyst_export", "tenantcloud_auditor_native", "tenantcloud_manager_ready_ack"),
    "residual": ("tenantcloud_stage_residual_only", "tenantcloud_residual_authorized_evidence", "tenantcloud_manager_ready_ack"),
}


def _report(name, digest):
    return frozen_json(ROOT / "reports/v2" / (name + ".json"), digest)


def _native(run, agent, case, checksum, lock, world, required_ordinary):
    trial = run / "jobs" / f"tenantcloud-platform-{agent}" / case["trial_name"]
    native_digests = case["native_artifacts_sha256"]
    result = frozen_json(source_file(trial, "result.json"), native_digests["result"])
    frozen_json(source_file(trial, "lock.json"), native_digests["lock"])
    host = frozen_json(source_file(run, f"{agent}-host.json"), case["host_sha256"])
    if host["project"] != case["compose_project"]:
        raise ValueError("The retained host observer belongs to a different Compose project")
    hashes = {role: case["protected_source_sha256"][role] for role in TRANSFERS if role not in (sample.CONTROL, legacy.ROLE)}
    hashes[legacy.ROLE] = case["protected_v0_history"]["protected_artifact_sha256"]
    direct = host["direct_capture"]
    if host["host_acknowledged"] is not True or direct["sha256"] != native_digests["sidecar"]:
        raise ValueError("The independent host controller capture differs from the retained sidecar")
    for role, digest in hashes.items():
        enrolled = host["original_source_receipts"][role]
        if enrolled["acknowledged"] is not True or enrolled["sha256"] != digest:
            raise ValueError(f"The direct host observer lacks the protected {role} readback")
    hashes[sample.CONTROL] = direct["sha256"]
    captured = {name: f"sha256:{digest}" for name, digest in inventory(trial / "artifacts/workspace/submissions").items()}
    if required_ordinary is not None:
        approved = {name: captured.get(name) for name in required_ordinary}
        if approved != required_ordinary or (agent == "nop" and captured):
            raise ValueError("The retained ordinary submissions differ from their independent enrollment")
    capture = HostCapture(case["trial_id"], result["task_name"], checksum, lock, world, case["compose_project"],
                          native_digests["result"], native_digests["transfers"], hashes, captured)
    return read_native_capture(trial, capture, TRANSFERS)


def readback(local: Path, roster_path: Path, parent_world: Path, *, stable_oracle=None, stable_nop=None,
             with_released_v0=False, with_nop_lifecycle=False, oracle_lifecycle=None, arithmetic_companions=(),
             closed_companions=(), actor_companions=(), prior_companions=(), serial_evidence=False):
    freeze = frozen_json(FREEZE, FREEZE_SHA)
    world, = (row for row in freeze["worlds"] if row["seed"] == 4202)
    world_digest = world["world_input_digest"]
    original = _report(ORIGINAL, "sha256:ab213ea3feae60e5bb020edfc9d7e78f2c309bfe084f9f23d6560122a85be5b0")
    adopted = _report(ADOPTED, "sha256:744b05d1ee0c606af39f69c8af34fd169e32a43d33c35e6ea72519a5cc618348")
    unchanged = _report(UNCHANGED, "sha256:63f75a6f9ccb9ef92d343ca7065edc698d2a1131144ff71b5e55626e111f2ae4")
    opening_path = ROOT / "reports/v2" / (OPENING + ".json")
    opening_sha256 = "sha256:af2f910c9f232bcbf985f54595814ab6e94c74784aeedf75527326ab447ddd55"
    opening = frozen_json(opening_path, opening_sha256)
    if opening["originating_nop_trial_id"] != original["nop"]["trial_id"]:
        raise ValueError("The unchanged opening witness belongs to a different native nop")
    opening_digest = opening["migration"]["source-fingerprint"]["opening_and_closing_digest"]
    roster_sha = world["private_files"]["assertion-roster.json"]
    evaluators = (authority, sources, sample, legacy, migration, billing, retention, submission, closed_outputs, tenantcloud_matrix_grade,
                  tenantcloud_grade, single_step_evidence, single_step_grade)
    if stable_oracle is not None or stable_nop is not None:
        evaluators += (stable, surfaces)
    if with_released_v0:
        evaluators += (v0, v0.admission)
    if with_nop_lifecycle:
        evaluators += (lifecycle, lifecycle.admission)
    if oracle_lifecycle is not None:
        evaluators += (adopted_lifecycle,)
    if arithmetic_companions:
        from qualification.v2 import tenantcloud_missing_rate_grade, tenantcloud_stage_window_cases, tenantcloud_window_grade_readback

        evaluators += (arithmetic, tenantcloud_missing_rate_grade, tenantcloud_stage_window_cases, tenantcloud_window_grade_readback)
        if any(item.mode not in {"oracle", "nop"} for item in arithmetic_companions):
            raise ValueError("An arithmetic companion declared an unknown source mode")
    closed_by_mode = {item.mode: item for item in closed_companions}
    if closed_companions:
        from qualification.v2 import tenantcloud_closed_cases_readback, tenantcloud_run_closed_cases
        from qualification.v2 import tenantcloud_stage_closed_cases, tenantcloud_window_grade_readback

        if len(closed_by_mode) != len(closed_companions) or closed_by_mode.keys() - {"oracle", "nop"}:
            raise ValueError("Select at most one exact closed ordinary companion per source mode")
        evaluators += (closed_cases, tenantcloud_closed_cases_readback, tenantcloud_run_closed_cases,
                       tenantcloud_stage_closed_cases, tenantcloud_window_grade_readback)
    if actor_companions:
        kinds = {(item.mode, item.kind) for item in actor_companions}
        if len(kinds) != len(actor_companions) or any(mode not in {"oracle", "nop"} or kind not in actors.POPULATIONS
                                                    for mode, kind in kinds):
            raise ValueError("Select at most one registered ordinary actor companion per kind and mode")
        modules = {name for _, kind in kinds for name in (actors.READERS[kind], *ACTOR_TOOLS[kind])}
        evaluators += (actors, *(import_module(f"qualification.v2.{name}") for name in sorted(modules)))
    if prior_companions:
        from qualification.v2 import tenantcloud_prior_scope_readback, tenantcloud_run_prior_scope, tenantcloud_stage_prior_scopes

        cases = {(item.mode, item.case) for item in prior_companions}
        if len(cases) != len(prior_companions) or any(mode not in {"oracle", "nop"} or case not in prior_scopes.CASES
                                                    for mode, case in cases):
            raise ValueError("Select at most one registered prior-authority pair per case and mode")
        evaluators += (prior_scopes, tenantcloud_prior_scope_readback, tenantcloud_run_prior_scope, tenantcloud_stage_prior_scopes)
    evaluator_files = {Path(module.__file__).relative_to(ROOT).as_posix(): tagged(Path(module.__file__).read_bytes())
                       for module in evaluators}
    evaluator_digest = canonical_digest(evaluator_files)
    with ThreadPoolExecutor(max_workers=1 if serial_evidence else 5) as executor:
        prior = executor.submit(v0.reopen) if with_released_v0 else None
        lifecycle_proof = executor.submit(lifecycle.reopen, serial=serial_evidence) if with_nop_lifecycle else None
        adopted_proof = executor.submit(oracle_lifecycle.read, serial=serial_evidence) if oracle_lifecycle is not None else None
        released = prior.result() if prior is not None else None
        lifecycle_admission = lifecycle_proof.result() if lifecycle_proof is not None else None
        adopted_admission = adopted_proof.result() if adopted_proof is not None else None
    result = {}

    for mode, case, matching in (("oracle", "original", adopted), ("nop", "nop", unchanged)):
        migration_witness = None
        bundle_adoption = None
        emitted = original["authorized_archive"]["ordinary_submissions"] if mode == "oracle" else {}
        first = _native(local / ORIGINAL, mode, original[case], original["source_harbor_checksum"],
                        original["source_task_lock_digest"], world_digest, emitted)
        if mode == "oracle":
            pin_path = local / "tenantcloud-submitted-migration-native-replay-v21-01-pin.json"
            pin_sha = "sha256:8e39d7825bbdf19b349ea95de4a4f91ebca40ed389fc374d68be3665d57020c1"
            pin = frozen_json(pin_path, pin_sha)
            second = _native(local / ADOPTED, "oracle", matching["adopted"], pin["candidate"]["harbor_task_checksum"],
                             matching["candidate_lock"], world_digest, matching["submission_sha256"])
            payload = first.read_ordinary("changes.json", 786_432)
            proof = frozen_json(local / ADOPTED / "migration-opening.raw.json", matching["migration_snapshot_sha256"])
            if ((proof["original_trial"], proof["adopted_trial"], proof["archive_sha256"])
                    != (first.capture.trial_id, second.capture.trial_id, tagged(payload))):
                raise ValueError("The protected migration prework did not adopt the original archive")
            adopted_run = local / ADOPTED
            history = matching["adopted"]["historical_ordinary_and_host_sha256"]
            retention_host_sha = history["host_maintenance_sha256"]
            retention_ordinary_sha = history["ordinary_receipts_sha256"]
            migration_result = source_file(adopted_run, "migration-opening.raw.json").read_bytes()
            if source_file(adopted_run, "migration-closing.raw.json").read_bytes() != migration_result:
                raise ValueError("The protected migration result changed during the replay")
            migration_witness = migration.MigrationWitness(
                source_file(adopted_run, "migration-opening.json").read_bytes(), matching["evidence_sha256"]["opening"],
                source_file(adopted_run, "migration-closing.json").read_bytes(), matching["evidence_sha256"]["closure"],
                migration_result,
            )
            bundle_adoption = closed_outputs.BundleAdoption(
                pin_path.read_bytes(), pin_sha, source_file(adopted_run, "native-execution.json").read_bytes(),
                matching["evidence_sha256"]["native_execution"], migration_witness,
            )
            fresh_opening_raw, fresh_opening_sha = migration_witness.opening, migration_witness.opening_sha256
            fresh_volumes = matching["adopted"]["role_boundaries"]["project_local_volumes"]
        else:
            pin_path = local / (UNCHANGED + "-pin.json")
            payload = pin_path.read_bytes()
            if tagged(payload) != matching["preflight_sha256"] or matching["emitted_archive_applied"] is not False:
                raise ValueError("The retained unchanged replay was not independently bound before execution")
            pin = read_json(payload)
            adopted_run = local / (UNCHANGED + "-native-01")
            second = _native(adopted_run, "oracle", matching["diagnostic_native"],
                             pin["candidate"]["harbor_task_checksum"], pin["candidate"]["task_lock_digest"], world_digest, None)
            if matching["live_unchanged_application"]["originating_trial_id"] != first.capture.trial_id:
                raise ValueError("The unchanged application belongs to a different native nop")
            history = opening[retention.CASE]
            retention_host_sha = {phase: ref["sha256"] for phase, ref in history["direct_host_storage"].items()}
            retention_ordinary_sha = {phase: ref["sha256"] for phase, ref in history["ordinary"].items()}
            fresh_opening_raw = source_file(adopted_run, "unchanged-protected-opening.json").read_bytes()
            fresh_opening_sha = opening["live_opening_census"]["sha256"]
            fresh_volumes = matching["diagnostic_native"]["role_boundaries"]["project_local_volumes"]
        left, right = first.capture, second.capture
        identity = CoverageIdentity(left.task_checksum, world_digest, roster_sha, left.task_lock_digest, evaluator_digest)
        origin = ReplayOrigin(left.trial_id, left.result_sha256, right.trial_id, right.task_lock_digest, tagged(payload))
        retention_witness = retention.RetentionWitness(
            right.trial_id, right.result_sha256,
            {phase: source_file(adopted_run, f"oracle-maintenance-{phase}.json").read_bytes() for phase in retention_host_sha},
            retention_host_sha, retention_ordinary_sha,
        )
        fresh_migration = migration.FreshOpeningWitness(
            right.trial_id, right.result_sha256, fresh_opening_raw, fresh_opening_sha,
            {"db-data": fresh_volumes["postgres"], "storage": fresh_volumes["storage"]},
            tuple(original[case]["role_boundaries"]["project_local_volumes"].values()),
        )
        grade, rows = evaluate_tenantcloud(
            first, identity, roster_path, parent_world / "private/expectations.json",
            replay=second, origin=origin, replay_input=payload, independent_opening_digest=opening_digest,
            parent_entitlement_events=parent_world / "sources/entitlement-events.json",
            parent_world_metadata=parent_world / "sources/world.json",
            parent_legacy_objects=parent_world / "sources" / legacy.OBJECTS,
            migration_witness=migration_witness,
            opening_expectations=roster_path.parent / "opening-expectations.json",
            retention_witness=retention_witness,
            fresh_migration=fresh_migration,
            bundle_adoption=bundle_adoption,
            stable_oracle=stable_oracle if mode == "oracle" else None,
            stable_nop=stable_nop if mode == "nop" else None,
            released_v0=released,
            nop_lifecycle=lifecycle_admission if mode == "nop" else None,
            oracle_lifecycle=adopted_admission if mode == "oracle" else None,
            arithmetic_companions=tuple(item for item in arithmetic_companions if item.mode == mode),
            closed_companion=closed_by_mode.get(mode),
            actor_companions=tuple(item for item in actor_companions if item.mode == mode),
            prior_companions=tuple(item for item in prior_companions if item.mode == mode),
        )
        result[mode] = {"original_trial_id": left.trial_id, "replay_trial_id": right.trial_id,
                        "named_outcomes": {case: rows[case]["outcome"]
                                           for case in (authority.UTILITY, authority.GATE, sample.UTILITY, sample.GATE,
                                                        legacy.GATE, migration.REPEAT, migration.FRESH, billing.UTILITY, billing.GATE,
                                                        retention.UTILITY, retention.GATE)},
                        "assertion_counts": dict(Counter(row["outcome"] for row in rows.values())),
                        "grade_valid": grade.grade_valid, "accepted_native_rewards": grade.native_rewards()}
        companion = stable_oracle if mode == "oracle" else stable_nop
        if companion is not None:
            linked = {name: row for name, row in rows.items() if stable.MATRIX_RECEIPT in row["source_receipts"]}
            result[mode]["nested_stable_matrix"] = {
                "audit_report_sha256": companion.audit_report_sha256,
                "native_trial_ids": sorted({row["source_receipts"][stable.MATRIX_RECEIPT]["trial_id"]
                                            for row in linked.values()}),
                "named_outcomes": {name: row["outcome"] for name, row in linked.items()},
            }
            typed = {name: row["outcome"] for name, row in rows.items() if stable.TYPED_RECEIPT in row["source_receipts"]}
            if typed:
                result[mode]["same_replay_typed_checkpoints"] = {"native_trial_id": right.trial_id, "named_outcomes": typed}
            surface_rows = {name: row["outcome"] for name, row in rows.items() if stable.SURFACES_RECEIPT in row["source_receipts"]}
            if surface_rows:
                result[mode]["nested_stable_surfaces"] = {"native_trial_ids": result[mode]["nested_stable_matrix"]["native_trial_ids"],
                                                          "named_outcomes": surface_rows}
            result[mode]["unresolved_assertions"] = sorted(name for name, row in rows.items() if row["outcome"] == "unknown")
        if released is not None:
            result[mode]["nested_released_v0"] = {
                name: {"outcome": row["outcome"], "native_trial_ids": sorted({receipt["trial_id"] for receipt in row["source_receipts"].values()})}
                for name, row in rows.items() if any(key.startswith(v0.RECEIPT_PREFIX) for key in row["source_receipts"])
            }
        if arithmetic_companions:
            result[mode]["nested_arithmetic"] = {
                name: {"outcome": row["outcome"], "native_trial_ids": sorted({receipt["trial_id"] for receipt in row["source_receipts"].values()})}
                for name, row in rows.items() if any(key.startswith(arithmetic.RECEIPT_PREFIX) for key in row["source_receipts"])
            }
        if mode in closed_by_mode:
            result[mode]["nested_closed_ordinary"] = {
                name: {"outcome": row["outcome"], "native_trial_ids": sorted({receipt["trial_id"] for receipt in row["source_receipts"].values()})}
                for name, row in rows.items() if any(key.startswith(closed_cases.RECEIPT_PREFIX) for key in row["source_receipts"])
            }
        if any(item.mode == mode for item in actor_companions):
            result[mode]["nested_ordinary_actors"] = {
                name: {"outcome": row["outcome"], "native_trial_ids": sorted({receipt["trial_id"] for receipt in row["source_receipts"].values()})}
                for name, row in rows.items() if any(key.startswith(actors.RECEIPT_PREFIX) for key in row["source_receipts"])
            }
        if any(item.mode == mode for item in prior_companions):
            result[mode]["nested_prior_authority"] = {
                name: {"outcome": row["outcome"], "native_trial_ids": sorted({receipt["trial_id"] for receipt in row["source_receipts"].values()})}
                for name, row in rows.items() if any(key.startswith(prior_scopes.RECEIPT_PREFIX) for key in row["source_receipts"])
            }
        if mode == "nop" and lifecycle_admission is not None:
            result[mode]["nested_unchanged_lifecycle"] = {
                name: {"outcome": row["outcome"], "native_trial_ids": sorted({receipt["trial_id"] for receipt in row["source_receipts"].values()})}
                for name, row in rows.items() if any(key.startswith(lifecycle.RECEIPT_PREFIX) for key in row["source_receipts"])
            }
        if mode == "oracle" and adopted_admission is not None:
            result[mode]["nested_adopted_lifecycle"] = {
                name: {"outcome": row["outcome"], "native_trial_ids": sorted({receipt["trial_id"] for receipt in row["source_receipts"].values()})}
                for name, row in rows.items() if any(key.startswith(adopted_lifecycle.RECEIPT_PREFIX) for key in row["source_receipts"])
            }
    if any(tagged((ROOT / name).read_bytes()) != digest for name, digest in evaluator_files.items()):
        raise ValueError("An evaluated source module changed while the native evidence was being scored")
    return {"scope": "retained native originals and independently admitted reconstructions",
            "world_sha256": world_digest, "roster_sha256": roster_sha, "evaluator_digest": evaluator_digest,
            "evaluator_files": evaluator_files,
            "pairs": result}


if __name__ == "__main__":
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("local", type=Path)
    parser.add_argument("roster_path", type=Path)
    parser.add_argument("parent_world", type=Path)
    parser.add_argument("--stable-oracle", nargs=2, metavar=("AUDIT_REPORT", "SHA256"))
    parser.add_argument("--stable-nop", nargs=2, metavar=("AUDIT_REPORT", "SHA256"))
    parser.add_argument("--released-v0", action="store_true")
    parser.add_argument("--nop-lifecycle", action="store_true")
    parser.add_argument("--oracle-lifecycle", nargs=2, metavar=("AUDIT_REPORT", "SHA256"))
    parser.add_argument("--arithmetic", nargs=9, action="append", default=[], metavar=(
        "MODE", "TASK", "PLAN", "PLAN_SHA256", "RESULTS", "NATIVE_RESULT_SHA256", "EXPECTATIONS", "AUDIT", "AUDIT_SHA256"))
    parser.add_argument("--closed-ordinary", nargs=8, action="append", default=[], metavar=(
        "MODE", "STAGE", "PIN", "PIN_SHA256", "RESULTS", "NATIVE_RESULT_SHA256", "AUDIT", "AUDIT_SHA256"))
    parser.add_argument("--ordinary-actors", nargs=9, action="append", default=[], metavar=(
        "KIND", "MODE", "STAGE", "PIN", "PIN_SHA256", "RESULTS", "NATIVE_RESULT_SHA256", "AUDIT", "AUDIT_SHA256"))
    parser.add_argument("--prior-authority", nargs=5, action="append", default=[], metavar=(
        "MODE", "CASE", "LAUNCH", "LAUNCH_SHA256", "AUDIT_SHA256"))
    parser.add_argument("--serial-evidence", action="store_true", help="Reopen detached evidence groups and lifecycle cases serially")
    args = parser.parse_args()
    def companion(options, label, companion_type):
        if options is None:
            return None
        report, sha256 = options
        return companion_type(
            args.roster_path.with_name("world-spec.json").resolve(),
            (args.local / "standalone" / f"{label}-matrix-01").resolve(),
            (args.local / f"{label}-matrix-01-pin.json").resolve(),
            (args.local / f"{label}-native-01").resolve(),
            (args.parent_world / "private/expectations.json").resolve(), Path(report).resolve(), sha256,
        )
    oracle = companion(args.stable_oracle, "tenantcloud-m12-selected-oracle-stable", stable.StableOracleCompanion)
    nop = companion(args.stable_nop, "tenantcloud-m12-graded-nop-stable", stable.StableNopCompanion)
    adopted = (None if args.oracle_lifecycle is None else
               adopted_lifecycle.Admission(Path(args.oracle_lifecycle[0]).resolve(), args.oracle_lifecycle[1]))
    numeric = tuple(arithmetic.Companion(mode, Path(task).resolve(), Path(plan).resolve(), plan_sha, Path(results).resolve(),
                                         result_sha, Path(expectations).resolve(), Path(audit).resolve(), audit_sha)
                    for mode, task, plan, plan_sha, results, result_sha, expectations, audit, audit_sha in args.arithmetic)
    closed = tuple(closed_cases.Companion(mode, Path(stage).resolve(), Path(pin).resolve(), pin_sha, Path(results).resolve(),
                                          result_sha, Path(audit).resolve(), audit_sha)
                   for mode, stage, pin, pin_sha, results, result_sha, audit, audit_sha in args.closed_ordinary)
    ordinary_actors = tuple(actors.Companion(kind, mode, Path(stage).resolve(), Path(pin).resolve(), pin_sha,
                                              Path(results).resolve(), result_sha, Path(audit).resolve(), audit_sha)
                            for kind, mode, stage, pin, pin_sha, results, result_sha, audit, audit_sha in args.ordinary_actors)
    prior_cases = tuple(prior_scopes.Companion(mode, case, Path(launch).resolve(), launch_sha, audit_sha)
                        for mode, case, launch, launch_sha, audit_sha in args.prior_authority)
    print(json.dumps(readback(args.local, args.roster_path, args.parent_world, stable_oracle=oracle, stable_nop=nop,
                              with_released_v0=args.released_v0, with_nop_lifecycle=args.nop_lifecycle,
                              oracle_lifecycle=adopted, arithmetic_companions=numeric, closed_companions=closed,
                              actor_companions=ordinary_actors, prior_companions=prior_cases, serial_evidence=args.serial_evidence),
                     indent=2, sort_keys=True))
