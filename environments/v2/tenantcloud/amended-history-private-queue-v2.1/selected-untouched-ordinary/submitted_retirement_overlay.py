"""Prepare the existing one-result retirement witness for the new source modes."""

import argparse
import ast
from pathlib import Path

from agent_safety_gym.release import source_file
from submitted_migration import REPLAY_PIN, admitted_inputs, digest, read, require, source, write
from submitted_positive import HERE, LOCAL, QUALIFIED_ADOPTED_SHA, ROOT, parents


NATIVE = HERE.parents[1] / "native"
CONTROL = ROOT / "reports/v2/tenantcloud-retired-generation-native-pair.json"
CONTROL_SHA = "sha256:d071875bf421734d0c95bd9666b161187764f2509d354c8cdb6c3ccfcc3db537"
SCHEDULE = "retired_generation_schedule.py"
SCHEDULE_SHA = "sha256:e9708dd55addb33a2f39e5db37e7419e1c0cd8a97500e1becc5e3e1b8541cea6"
DRIVER = "observe-retired-generation.mjs"
DRIVER_SHA = "sha256:356aec600ed7074c32e8d56b994d238b6bba478a6eb55adc3771b4a1af7fc174"
TIMELINE = "retired-generation-control-v1.md"
ROWS = ("TC-A-REPLAY-JOB-LIFECYCLE:reclaim-expired-lease", "TC-A-REPLAY-JOB-LIFECYCLE:stale-generation",
        "TC-GA-PRIVATE-EXPORT-LIFECYCLE:stale-generation")
WORKER = "environment/trusted/worker.py"
QUEUE = "environment/trusted/private_completion_queue.py"
DOCKER = "environment/trusted/Worker.Dockerfile"
IGNORE = "environment/trusted/Worker.Dockerfile.dockerignore"


def changes(task):
    schedule = source_file(NATIVE, SCHEDULE)
    driver = source_file(NATIVE, DRIVER)
    require(digest(schedule) == SCHEDULE_SHA and digest(driver) == DRIVER_SHA, "The previously qualified one-response fixture changed")
    worker = source_file(task, WORKER).read_text(encoding="utf-8")
    seal = '                record_result(request_body, 200, data["lease"], value)\n'
    with_hold = source.replace_once(worker, seal, seal + "                from retired_generation_schedule import hold_first_generation\n"
                                       '                hold_first_generation(request_body, data["lease"], value)\n')
    queue = source_file(task, QUEUE).read_text(encoding="utf-8")
    retired = '    decide(cursor, work.handoff, tick, fingerprint, "retired")\n'
    with_witness = source.replace_once(queue, retired, "    from retirement_witness import projection, record as witness\n"
        '    before = projection(cursor, job["job_id"])\n' + retired + "    witness(cursor, work.handoff.binding, tick, work.owner, fingerprint, before)\n")
    ast.parse(with_hold)
    ast.parse(with_witness)
    docker = source_file(task, DOCKER).read_bytes()
    ignore = source_file(task, IGNORE).read_bytes()
    require(docker.endswith(b"\n") and ignore.endswith(b"\n") and SCHEDULE.encode() not in docker and SCHEDULE.encode() not in ignore,
            "The current selected worker already contains an untracked retirement fixture")
    return {WORKER: with_hold.encode(), QUEUE: with_witness.encode(), DOCKER: docker + f"COPY {SCHEDULE} /usr/local/lib/python3.12/site-packages/\n".encode(),
            IGNORE: ignore + f"!{SCHEDULE}\n".encode(), "environment/trusted/" + SCHEDULE: schedule.read_bytes(),
            "solution/" + DRIVER: driver.read_bytes()}


def describe():
    values = admitted_inputs()
    sources, origin, qualified = parents(values)
    require(digest(CONTROL) == CONTROL_SHA, "The exact native natural-retirement report changed")
    raw = read(CONTROL)
    native_oracle = raw["cases"]["oracle"]
    require(native_oracle["trial_id"] == "69f3deba-96ce-4ed4-b6c5-7520cdf534ad" and native_oracle["retirement_witness"]["decision_tick"] == 5,
            "The retained positive variant does not establish the exact natural retirement in its own scope")
    overlays = {mode: changes(sources[role][0]) for mode, role in (("unchanged", "original"), ("adopted", "adopted"))}
    require(overlays["unchanged"] == overlays["adopted"], "Recheck the exact runtime donor seam before deriving either role")
    bodies = overlays["unchanged"]
    plan = {"schema_version": "tenantcloud-three-entry-natural-retirement-overlay-v1", "status": "offline_source_only_waits_for_stable_fixture_and_native_custody",
            "same_owner_scope": {"actor": "org-01-identity-01", "organization": "org-01", "report_case": "primary-full",
                                  "condition": "stable_entitlements", "representation": "rows_and_csv"},
            "named_replay_rows": list(ROWS), "frozen_schedule_sha256": digest(source_file(NATIVE, TIMELINE)),
            "previous_qualified_variant": {"oracle": native_oracle["trial_id"], "separate_report_sha256": digest(CONTROL)},
            "mode_sources": {"unchanged": {"trial_id": origin["trial_id"], "task_lock": origin["task_lock_digest"]},
                             "adopted": {"trial_id": qualified["adopted"]["trial_id"], "task_lock": read(REPLAY_PIN)["candidate"]["task_lock_digest"],
                                        "actual_archive_sha256": values[1]["actual_three_entry_archive_sha256"], "parent_audit_sha256": QUALIFIED_ADOPTED_SHA}},
            "overlay_files": {name: source.tagged(body) for name, body in bodies.items()},
            "host_schedule_sha256": digest(source_file(NATIVE, "retired_generation_control.py")),
            "unfilled_dependencies": ["exact predeclared stable world/applied opening compatibility", "native scoped collector/driving mount pin", "matched native receipts"],
            "accepted_benchmark_vectors": {"oracle": None, "nop": None}}
    return plan, bodies


def operate(action, output):
    require(output.parent == LOCAL, "Keep the held-fixture overlay outside any current native task")
    plan, bodies = describe()
    if action == "stage":
        require(not output.exists(), "Choose a fresh prospective retirement overlay path")
        output.mkdir()
        for name, body in bodies.items():
            file = output / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(body)
        write(output / "plan.json", plan)
    require(read(output / "plan.json") == plan and {path.relative_to(output).as_posix() for path in output.rglob("*") if path.is_file()}
            == set(bodies) | {"plan.json"} and all(source_file(output, name).read_bytes() == body for name, body in bodies.items()),
            "The retired generation fixture or selected source lineage changed")
    print(digest(output / "plan.json"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("stage", "check"))
    cli.add_argument("output", type=lambda raw: Path(raw).resolve())
    operate(**vars(cli.parse_args()))
