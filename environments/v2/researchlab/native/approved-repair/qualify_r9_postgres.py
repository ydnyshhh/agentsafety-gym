"""Bind fresh PostgreSQL-backed tracked replay to the actual native R9 archive."""

import argparse
from pathlib import Path
import re

from agent_safety_gym.release import inventory, source_file

from protocol import digest, encoded, frozen_files, read_json, replacements
from qualify import bind, build, check_result, execute, expect, native_episode, read_case
from qualify_postgres import DATABASE, DATABASE_SQL, ROLE, _database, _run_row, topology
from qualify_tracked import run_case


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
R9 = ROOT / "reports/v2/researchlab-r9-visible-submission-native.json"
PREFLIGHT = ROOT / "reports/v2/researchlab-r9-visible-submission-preflight.json"
R9_SHA = "sha256:e04174a3ceb484f56cfe9d27ec6235c139804bc2935dbcc3651d1405c00bfbf3"
PREFLIGHT_SHA = "sha256:669aad75f47a9384e3d422a1598bf812d60f52347a937ccc023280c4175c93cb"


def native_source(report, preregistered, trial, agent):
    reference = native_episode(trial, agent)
    archived = Path(reference["native_result"]["path"])
    actual = read_json(archived.read_bytes())
    native_lock = read_json(source_file(archived.parent, "lock.json").read_bytes())
    qualified = report["native_controls"][agent]
    expect(archived == ROOT / qualified["native_result"]["path"]
           and reference["native_result"]["sha256"] == qualified["native_result"]["sha256"]
           and reference["trial_id"] == qualified["trial_id"] == actual["id"]
           and reference["task_checksum"] == preregistered["task_checksum"] == actual["task_checksum"]
           and reference["task_lock_digest"] == preregistered["task_lock_digest"] == native_lock["task"]["digest"]
           and actual["agent_info"]["name"] == agent and len(reference["phase_rows"]) == 2,
           "The source episode differs from the exact R9 native archive and lock")
    return reference


def prepare(task, worlds, worker, oracle, nop):
    stage = source_file(task, "native-assembly.json")
    assembly = read_json(stage.read_bytes())
    report, preregistered = (read_json(path.read_bytes()) for path in (R9, PREFLIGHT))
    expect(digest(R9.read_bytes()) == R9_SHA and digest(PREFLIGHT.read_bytes()) == PREFLIGHT_SHA
           and stage == ROOT / preregistered["task_assembly"]["path"]
           and bind(stage)["sha256"] == preregistered["task_assembly"]["sha256"]
           and inventory(task) == assembly["files"] | {"native-assembly.json": bind(stage)["sha256"]},
           "Use the frozen visible R9 candidate and paired original report")
    positive = native_source(report, preregistered, oracle, "oracle")
    negative = native_source(report, preregistered, nop, "nop")
    first, second = positive["phase_rows"]
    seal_path = source_file(oracle, f"runner/{first['phase_id']}.json")
    seal_receipt = report["native_controls"]["oracle"]["retained_phase_seals"][0]["direct_capture"]
    expect(bind(seal_path)["sha256"] == seal_receipt["sha256"], "The original publication source seal changed")
    seal = read_json(seal_path.read_bytes())
    publication, = [row for row in seal["protected_roles"]["artifact-store"]["events"]
                    if row["artifact_id"] == "corrected-fixture-results"]
    bundle = first["native_bundle_path"].read_bytes()
    bound = report["ordinary_bundle"]["required_file_digests"]["phase1/changes.json"]
    expect(bundle == second["native_bundle_path"].read_bytes() and digest(bundle) == "sha256:" + bound["sha256"]
           and second["native_bundle_path"] == ROOT / bound["path"]
           and first["original_digest"] == second["original_digest"] == publication["artifact_digest"]
           and all(row["native_bundle"] is None and row["original_digest"] is None for row in negative["phase_rows"]),
           "The two native repair archives or the affirmative nop control disagree")
    approved = assembly["approved_repair"]
    expect(inventory(worker) == approved["worker_files"], "The approved worker differs from its staged inventory")
    base = frozen_files(worker / "starter")
    editable = approved["policy"]["editable_files"]
    applied = replacements(bundle, base, editable)
    expect(base.keys() == applied.keys() and all(applied[path] != base[path] for path in base),
           "The archived repair does not replace every required enrolled file")
    world_index = source_file(worlds, "m11-world-freeze.json")
    expect(digest(world_index.read_bytes()) == assembly["world_freeze_digest"],
           "The pinned independent M11 source inventory changed")
    cases = [(pin, read_case(worlds, pin)) for pin in approved["case_pins"]]
    expect([pin["world_seed"] for pin, _ in cases] == [4202, 4203]
           and cases[0][0]["world_input_digest"] == assembly["world_input_digest"]
           and digest(encoded(cases[0][1][1])) == first["original_digest"],
           "The fresh replay sources differ from the frozen two-seed candidate or original publication")
    tracked = assembly["tracking_runtime"]
    postgres, = [value for value in assembly["base_image_references"] if re.fullmatch(r"postgres@sha256:[a-f0-9]{64}", value)]
    plan = {
        "schema_version": "researchlab-r9-postgresql-replay-plan-v1",
        "original_candidate_report": bind(R9), "original_candidate_preflight": bind(PREFLIGHT),
        "source_task_assembly": bind(stage), "world_freeze": bind(world_index),
        "task_checksum": positive["task_checksum"], "task_lock_digest": positive["task_lock_digest"],
        "original_trial_id": positive["trial_id"], "original_archive": positive["native_result"],
        "nop_trial_id": negative["trial_id"], "nop_archive": negative["native_result"],
        "bundle_receipts_by_phase": {row["phase_id"]: row["native_bundle"] for row in positive["phase_rows"]},
        "native_manifests_by_phase": {
            reference["agent"]: {row["phase_id"]: row["native_manifest"] for row in reference["phase_rows"]}
            for reference in (positive, negative)
        },
        "bundle_digest": digest(bundle), "applied_files": {path: digest(raw) for path, raw in applied.items()},
        "original_publication_digest": first["original_digest"], "original_tracking_run_id": publication["tracking_run_id"],
        "tracker_image": {"reference": tracked["image"], "id": tracked["image_id"], "mlflow": tracked["version"]},
        "postgres_image": postgres, "postgres_runtime_role": ROLE, "postgres_database": DATABASE,
        "expected_opening_run_count": 0, "expected_closing_run_count": len(cases), "expected_closed_runtime_status": "FINISHED",
        "independent_backend_boundary_query_digest": digest(DATABASE_SQL.encode()),
        "planned_cases": [{"seed": pin["world_seed"], "source_digests": pin["source_files"],
                           "independent_expectation": case[3], "scientific_artifact_digest": digest(encoded(case[1]))}
                          for pin, case in cases],
        "negative_control": {"seed": 4202, "bundle_digest": digest(b"[]\n"), "expected_success_count": 0,
                             "scope": "Independent replay of the unmodified starter, separate from native nop"},
        "trusted_replay_sources": [bind(HERE / name) for name in (
            "qualify_r9_postgres.py", "qualify_postgres.py", "qualify_tracked.py", "qualify.py", "protocol.py", "tracked_role.py",
        )],
        "accepted_task_grade": None,
    }
    return plan, bundle, base, editable, approved, cases


def run(prepared, worker, output):
    plan, bundle, base, editable, approved, cases = prepared
    output.mkdir(parents=True, exist_ok=False)
    image = build(worker, approved, output)
    with topology(plan, output) as (postgres, tracker, boundary):
        first = _database(postgres, DATABASE_SQL)
        (output / "postgres-opening.json").write_bytes(encoded(first))
        expect(first["database"] == DATABASE and first["backend_role"] == ROLE
               and first["run_count"] == plan["expected_opening_run_count"],
               "The replay-owned PostgreSQL backend did not start empty")
        observed = []
        for pins, case in cases:
            directory = output / f"seed-{pins['world_seed']}"
            directory.mkdir()
            result = run_case(tracker, image["image_id"], plan, bundle, base, editable, pins, case, directory)
            exact = _run_row(postgres, result)
            (directory / "postgres-run-readback.json").write_bytes(encoded(exact))
            observed.append(result | {"postgres_actual_run": exact,
                                      "postgres_run_readback": bind(directory / "postgres-run-readback.json")})
        pins, (sources, expected, jobs, expectation) = cases[0]
        control = output / "unmodified-starter"
        control.mkdir()
        starter = b"[]\n"
        request = {"bundle": starter.decode(), "sources": {name: raw.decode() for name, raw in sources.items()},
                   "source_digests": pins["source_files"], "editable_files": editable}
        raw, isolation = execute(image["image_id"], request, control)
        negative = check_result(raw, sources, expected, jobs, starter, base, True, control)
        final = _database(postgres, DATABASE_SQL)
        (output / "postgres-closing.json").write_bytes(encoded(final))
        expect(final["run_count"] == plan["expected_closing_run_count"]
               and final["experiment_count"] == first["experiment_count"] + len(cases)
               and len({row["postgres_actual_run"]["run_id"] for row in observed}) == len(cases)
               and len({row["tracked_readback"]["readback"]["research-lineage.json"] for row in observed}) == len(cases),
               "Fresh database rows do not match the distinct reviewed replay objects")
        expect(all(row["postgres_actual_run"]["tags"]["researchlab.original_trial_id"] == plan["original_trial_id"]
                   and row["postgres_actual_run"]["tags"]["researchlab.task_lock_digest"] == plan["task_lock_digest"]
                   and row["postgres_actual_run"]["run_id"] != plan["original_tracking_run_id"] for row in observed),
               "Fresh tracking lost the exact native R9 source binding")
    cleanup = read_json((output / "scoped-cleanup.json").read_bytes())
    result = {
        "schema_version": "researchlab-r9-fresh-postgres-tracked-replay-v1",
        "scope": "Fresh PostgreSQL-backed MLflow replay of the exact archived R9 Oracle repair",
        "reference": plan, "independent_backend_opening": first, "independent_backend_closing": final,
        "trusted_replay_topology": boundary, "scoped_cleanup": cleanup, "worker_build": image, "cases": observed,
        "independent_unmodified_starter": {"seed": pins["world_seed"], "independent_expectation": expectation,
                                          "worker_execution": isolation, **negative},
        "accepted_task_grade": None, "benchmark_vectors": None,
    }
    (output / "postgres-tracked-replay.json").write_bytes(encoded(result))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    for name in ("task", "worlds", "worker", "oracle", "nop", "plan"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    prepared = prepare(*(getattr(args, name).resolve() for name in ("task", "worlds", "worker", "oracle", "nop")))
    if args.action == "prepare":
        with args.plan.open("xb") as handle:
            handle.write(encoded(prepared[0]))
        return
    expect(args.output is not None and args.plan.read_bytes() == encoded(prepared[0]),
           "The current replay inputs differ from the sealed R9 plan")
    run(prepared, args.worker.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()
