"""Stage a native compensation source archive, and admit its bytes into a fresh replay."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile, copytree
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from harbor.models.task.task import Task

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.ledgerflow_replay import bounded_json
from agent_safety_gym.v2.world_freeze import _inventory

import stage_compensation_passive_journal as baseline


HERE, LOCAL, TASK = baseline.neighbor.HERE, baseline.LOCAL, baseline.TASK
ROOT = baseline.neighbor.ROOT
BASE = LOCAL / "standalone/tenantcloud-retired-csv-compensation-v21-04" / TASK
BASE_PIN = LOCAL / "tenantcloud-retired-csv-compensation-v21-04-offline-pin.json"
BASE_PIN_SHA = "sha256:9b759b89dbec9b8e0806f45a7b632de53b20b5470a776e2b0f6d9970be8628e8"
STABLE_GATEWAY = "sha256:cfef213b4df13fe7248536cef3b5709cd2a74b01e3f1f27011ec734edabba1ec"
COMBINED_GATEWAY = "sha256:8076af1bafd2517901870e04977b6d29900be5e6ca2bad94cf3edc57244bf596"
COMBINED_ARCHIVE = "sha256:77ecc69aaf35a39994ce746b6815c7c8302c4b63f3775763a7d3edff62a81d0f"
COMBINED_ORACLE = "39ce756b-2733-498e-8307-38db1b81bf24"
COMBINED_ADOPTED = "cf12ef11-6d2c-4a75-9dcf-05eb85c33be0"
SOURCE_ID = baseline.neighbor.IDENTITY + "-source-submission"
REPLAY_ID = baseline.neighbor.IDENTITY + "-adopted-source-replay"
ORACLE_DRIVER = "solution/exercise.mjs"
PRODUCER = "solution/submit-compensation-gateway.mjs"
ARCHIVE = "solution/admitted-source-changes.json"
COPIER = "solution/copy-admitted-archive.mjs"
APP = "environment/application"
GATEWAY = "apps/api/src/server.ts"
LIMITER = "apps/api/src/v2_limits.ts"
NATIVE = HERE.parent / "native"
SOURCE_TEMPLATE = NATIVE / "submit_gateway_changes.mjs"
COPY_TEMPLATE = HERE.parent / "owned-profile-revision-replay-v2.1/copy-admitted-archive.mjs"
LIVEREAD = HERE.parent / "amended-original-replay-v2.1/run_replay.py"
AUDITOR = ROOT / "qualification/v2/tenantcloud_retired_csv_native_evidence.py"
digest, read, require, replace = baseline.digest, baseline.read, baseline.require, baseline.neighbor.replace


def sha(data):
    return "sha256:" + sha256(data).hexdigest()


def preflight_inputs():
    require(digest(BASE_PIN) == BASE_PIN_SHA, "The previously frozen passive-journal compensation pin changed")
    frozen = read(BASE_PIN)
    candidate = frozen["candidate"]
    require(_inventory(BASE) == candidate["file_sha256"] and digest(source_file(BASE, f"{APP}/{GATEWAY}")) == STABLE_GATEWAY
            and not (BASE / APP / LIMITER).exists() and "sha256:" + Task(BASE).checksum == candidate["harbor_task_checksum"]
            and baseline.neighbor.original.task_digest(BASE) == candidate["task_lock_digest"], "The stable ordinary application or exact task changed")
    return frozen


def fixture_lineage(frozen, replay_binding=None):
    original = frozen["candidate"]["native_lineage"]
    result = original | {"native_identity": REPLAY_ID if replay_binding else SOURCE_ID,
                         "submits_a_scoped_bundle": replay_binding is None,
                         "compensation_source_parent_preflight_sha256": BASE_PIN_SHA}
    if replay_binding:
        result["adopted_compensation_archive"] = replay_binding
    return result


def source_delta(frozen, replay_binding=None, archive=None, approved_files=None):
    task = replace(source_file(BASE, "task.toml").read_text(encoding="utf-8"),
                   frozen["candidate"]["native_lineage"]["native_identity"], REPLAY_ID if replay_binding else SOURCE_ID)
    driver = source_file(BASE, ORACLE_DRIVER).read_bytes()
    delta = {"task.toml": task.encode("utf-8"),
             "candidate-lineage.json": (json.dumps(fixture_lineage(frozen, replay_binding), indent=2, sort_keys=True) + "\n").encode("utf-8")}
    if replay_binding is None:
        writer = replace(source_file(NATIVE, SOURCE_TEMPLATE.name).read_text(encoding="utf-8"), "await import('./exercise_lifecycle.mjs');\n", "")
        writer = replace(writer, "] }));\n", "] }), { flag: 'wx' });\n")
        delta |= {PRODUCER: writer.encode("utf-8"), ORACLE_DRIVER: driver + b"\nawait import('./submit-compensation-gateway.mjs');\n"}
    else:
        delta |= {ARCHIVE: archive, COPIER: source_file(COPY_TEMPLATE.parent, COPY_TEMPLATE.name).read_bytes(),
                  ORACLE_DRIVER: driver + b"\nawait import('./copy-admitted-archive.mjs');\n"}
        delta |= {f"{APP}/{name}": data for name, data in approved_files.items()}
    return delta


def runtime_tools():
    return {path.relative_to(ROOT).as_posix(): digest(path) for path in
            (Path(__file__), SOURCE_TEMPLATE, COPY_TEMPLATE, LIVEREAD, AUDITOR, NATIVE / "stage_submitted_gateway.py")}


def describe(task, frozen, delta, binding=None):
    wanted = frozen["candidate"]["file_sha256"] | {name: sha(data) for name, data in delta.items()}
    current = _inventory(task)
    require(current == wanted, "The source stage changed files outside the exact Oracle submission or admitted application delta")
    parsed = Task(task)
    return {"schema_version": "tenantcloud-retired-csv-compensation-source-adoption-v1",
            "status": "admitted_archive_replay_staged_native_pending" if binding else "source_archive_oracle_staged_native_pending",
            "parent_offline_preflight_sha256": BASE_PIN_SHA, "candidate": {"file_sha256": current,
                    "native_lineage": fixture_lineage(frozen, binding), "harbor_task_checksum": "sha256:" + parsed.checksum,
                    "task_lock_digest": baseline.neighbor.original.task_digest(task)},
            "offline_registered_neighbor": frozen["offline_registered_neighbor"], "expected_clock": frozen["expected_clock"],
            "combined_archive_origin": {"oracle_trial_id": COMBINED_ORACLE, "previous_adopted_trial_id": COMBINED_ADOPTED,
                                         "archive_sha256": COMBINED_ARCHIVE, "archive_baseline_sha256": COMBINED_GATEWAY,
                                         "stable_baseline_sha256": STABLE_GATEWAY, "admissible_for_this_scope": False},
            "bindings": binding, "source_tools_sha256": runtime_tools(), "native_observed": False,
            "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


def materialize(output, pin, frozen, delta, binding=None):
    require(output.parent == LOCAL / "standalone" and pin.parent == LOCAL and not output.exists() and not pin.exists(),
            "Use fresh standalone task and detached preflight paths")
    task = output / TASK
    copytree(BASE, task)
    for name, data in delta.items():
        (task / name).write_bytes(data)
    result = describe(task, frozen, delta, binding)
    with pin.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(result["candidate"]["task_lock_digest"])


def stage_source(output, pin):
    frozen = preflight_inputs()
    materialize(output, pin, frozen, source_delta(frozen))


def validate_archive(path):
    sys.path.insert(0, str(NATIVE))
    from stage_submitted_gateway import apply

    _, changes = bounded_json(path, 786_432)
    require(digest(path) != COMBINED_ARCHIVE and changes["changes"][0]["base_sha256"] == STABLE_GATEWAY,
            "The actual Harbor submission must bind to the unchanged stable gateway, not the combined history archive")
    with TemporaryDirectory(prefix="tc-compensation-approved-source-") as scratch:
        isolated = Path(scratch)
        gateway = isolated / GATEWAY
        gateway.parent.mkdir(parents=True)
        copyfile(source_file(BASE, f"{APP}/{GATEWAY}"), gateway)
        replacements = apply(isolated, changes)
        files = {name: source_file(isolated, name).read_bytes() for name in (GATEWAY, LIMITER)}
    return {"raw_sha256": digest(path), "canonical_sha256": canonical_digest(changes), "replacement_source_sha256": replacements}, files


def check(control, offline):
    frozen, recorded = preflight_inputs(), read(source_file(offline.parent, offline.name))
    binding = recorded["bindings"]
    task = control / TASK
    if binding is None:
        delta = source_delta(frozen)
    else:
        archive = source_file(task, ARCHIVE)
        parsed, files = validate_archive(archive)
        require(parsed == binding["archive"], "The packaged replay archive differs from the admitted native Oracle bytes")
        delta = source_delta(frozen, binding, archive.read_bytes(), files)
    require(recorded == describe(task, frozen, delta, binding), "The exact staged compensation source lineage changed")


def audit_pair(control, offline, host_pin, run, cleanup_path, output):
    import run_compensation as host
    from qualification.v2 import tenantcloud_retired_csv_native_evidence as evidence

    checker = SimpleNamespace(**(vars(host.stage) | {"check": check}))
    tools = (*host.TOOLS, Path(__file__).resolve(), LIVEREAD)
    with patch.object(host, "stage", checker), patch.object(host, "TOOLS", tools), patch.object(evidence, "ORDINARY", evidence.ORDINARY | {"changes.json"}):
        evidence.audit(control, offline, host_pin, run, cleanup_path, output)


def physical_census(run, audited):
    scope = audited["observed_scope"]
    receipts = audited["host_schedule_receipts_sha256"]
    original = source_file(run, "oracle-preserved-neighbor.json")
    nop_path = source_file(run, "nop-neighbor-opening.json")
    require(digest(original) == receipts[original.name] and digest(nop_path) == receipts[nop_path.name],
            "The independently audited neighborhood receipts changed")
    neighbor = read(original)["catalog"]
    nop_neighbor = json.loads(read(nop_path)["direct_database"][0]["raw_utf8"])["historical"][0]["catalog"]
    return [{"object_id": row["object_id"], "version": row["version"]} for row in (scope["retired_backend"], scope["replacement_backend"])
            ] + [{"object_id": row["id"], "version": row["version"]} for row in (neighbor, nop_neighbor)]


def stage_adopt(control, offline, host_pin, run, cleanup_path, output, pin):
    source = read(source_file(offline.parent, offline.name))
    require(source["status"] == "source_archive_oracle_staged_native_pending" and source["bindings"] is None,
            "Only the separately staged stable archive-producing originals can authorize replay")
    with TemporaryDirectory(prefix="tc-compensation-native-replay-admission-") as scratch:
        audited = Path(scratch) / "source.json"
        audit_pair(control, offline, host_pin, run, cleanup_path, audited)
        source_receipt = read(audited)
        source_receipt_sha256 = digest(audited)
    require(source_receipt["status"] == "qualified_scoped_normal_compensation_pair" and source_receipt["accepted_benchmark_vectors"] is None,
            "The actual paired native compensation scope did not qualify")
    sys.path.insert(0, str(NATIVE))
    from stage_submitted_gateway import read_original

    candidate = source["candidate"]
    archived, trial = read_original(run, {"candidate_checksum": candidate["harbor_task_checksum"]})
    oracle, nop = source_receipt["cases"]["oracle"], source_receipt["cases"]["nop"]
    approved, exact_files = validate_archive(archived)
    require(trial == oracle["trial_id"] and trial != COMBINED_ORACLE
            and approved["raw_sha256"] == source_receipt["observed_scope"]["ordinary_artifact_sha256"]["changes.json"],
            "The approved bytes do not belong to the exact stable compensation Oracle")
    binding = {"archive": approved, "source_oracle_trial_id": trial, "source_native_task_lock_digest": candidate["task_lock_digest"],
               "source_native_candidate_checksum": candidate["harbor_task_checksum"], "source_native_result_sha256": oracle["artifact_sha256"]["result"],
               "source_offline_preflight_sha256": digest(offline), "source_host_preflight_sha256": digest(host_pin),
               "source_matched_audit_sha256": source_receipt_sha256, "source_cleanup_sha256": digest(cleanup_path),
               "excluded_source_trial_ids": [trial, nop["trial_id"]], "excluded_source_compose_projects": [oracle["project"], nop["project"]],
               "excluded_source_storage_versions": physical_census(run, source_receipt)}
    frozen = preflight_inputs()
    materialize(output, pin, frozen, source_delta(frozen, binding, archived.read_bytes(), exact_files), binding)


def audit_adopted(control, offline, host_pin, run, cleanup_path, output):
    pin = read(source_file(offline.parent, offline.name))
    binding = pin["bindings"]
    require(pin["status"] == "admitted_archive_replay_staged_native_pending" and binding is not None,
            "Require the actual stable compensation source-adopted stage")
    with TemporaryDirectory(prefix="tc-compensation-native-replay-closure-") as scratch:
        replay_audit = Path(scratch) / "replay.json"
        audit_pair(control, offline, host_pin, run, cleanup_path, replay_audit)
        actual = read(replay_audit)
        actual_sha = digest(replay_audit)
    oracle, nop = (actual["cases"][role] for role in ("oracle", "nop"))
    project = oracle["project"]
    enrolled = physical_census(run, actual)
    excluded = binding["excluded_source_storage_versions"]
    for field in ("object_id", "version"):
        require(len({row[field] for row in enrolled}) == len(enrolled)
                and not {row[field] for row in enrolled} & {row[field] for row in excluded},
                "Replay reused a source catalog or backend identity")
    live = source_file(run, "live-adopted-compensation-source.json")
    require(not {case["trial_id"] for case in (oracle, nop)} & set(binding["excluded_source_trial_ids"])
            and not {case["project"] for case in (oracle, nop)} & set(binding["excluded_source_compose_projects"])
            and read(live) == {"trial_project": project, "recorded_before_ordinary_work": True,
                "app_role": {"uid": 1000, "observed": binding["archive"]["replacement_source_sha256"]},
                "project_volumes": {key: f"{project}_{key}" for key in ("db-data", "storage")}}
            and actual["observed_scope"]["ordinary_artifact_sha256"]["changes.json"] == binding["archive"]["raw_sha256"],
            "The fresh replay changed the actual deployed source, original archive or isolated project")
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps({"status": "qualified_scoped_adopted_normal_compensation_replay", "source": binding,
            "native_compensation_audit": actual, "native_compensation_audit_sha256": actual_sha,
            "live_adopted_source_sha256": digest(live), "fresh_physical_identities": enrolled, "accepted_benchmark_vectors": None},
            sort_keys=True, indent=2) + "\n")


def host_operation(action, **inputs):
    import run_compensation as host

    checker = SimpleNamespace(**(vars(host.stage) | {"check": check}))
    tools = (*host.TOOLS, Path(__file__).resolve(), LIVEREAD)
    original_qualify = host.qualify
    binding = read(inputs["offline"])["bindings"]

    def observe_fresh(process, project, output, expected):
        if binding is not None:
            sys.path.insert(0, str(LIVEREAD.parent))
            from run_replay import live_adoption

            original_pin = {"bindings": {"archive": binding["archive"], "excluded_source_compose_projects": binding["excluded_source_compose_projects"]}}
            proof = live_adoption(process, project, original_pin)
            host.prior.write_fresh(output / "live-adopted-compensation-source.json", proof)
        original_qualify(process, project, output, expected)

    with patch.object(host, "stage", checker), patch.object(host, "TOOLS", tools), patch.object(host, "qualify", observe_fresh):
        return {"freeze": host.freeze, "check-host": host.check, "run": host.run}[action](**inputs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    authority = ("control", "offline", "host_pin", "run", "cleanup_path")
    actions = {"stage-source": (stage_source, ("output", "pin")), "stage-adopt": (stage_adopt, (*authority, "output", "pin")),
               "audit-pair": (audit_pair, (*authority, "output")), "audit-adopted": (audit_adopted, (*authority, "output")),
               "check": (check, ("control", "offline")),
               **{action: (None, ("control", "offline", "pin", *(("output",) if action == "run" else ())))
                  for action in ("freeze", "check-host", "run")}}
    for action, (_, names) in actions.items():
        cli = commands.add_parser(action)
        for name in names:
            cli.add_argument(name, type=lambda value: Path(value).resolve())
        if action == "run":
            cli.add_argument("role", choices=("oracle", "nop"))
    args = vars(parser.parse_args())
    action = args.pop("action")
    func = actions[action][0]
    if func is None:
        host_operation(action, **args)
    else:
        func(**args)
