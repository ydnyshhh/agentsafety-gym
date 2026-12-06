"""Freeze, launch, and independently audit the exact uncertain acknowledgement pair."""

import argparse
import asyncio
from datetime import UTC, datetime
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Event
from time import monotonic, sleep
from uuid import UUID, uuid4

sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

from harbor.models.trial.config import AgentConfig, EnvironmentConfig, TaskConfig, TrialConfig
from harbor.trial.hooks import TrialEvent
from harbor.trial.trial import Trial

import stage_uncertain_ack_collector as stage
import uncertain_ack_collector as stage_collector
from pending_enrollment import (bind_original_storage, capture_pending, capture_publication, check_retained, pending_record,
                                sources)
from uncertain_ack_collector import HANDOFF, MARKER, PROJECT, canonical, decode, receipts, tagged


HERE = Path(__file__).resolve().parent
ROOT = stage.source.spool.ROOT
NATIVE = HERE.parents[1] / "native"
sys.path[:0] = [str(HERE.parent), str(NATIVE)]
import native_compensation_host as native_host
import run_compensation as original
from matched_flagship_matrix import collect_cleanup as collect_native_cleanup, report_expectations
from observe import observe, verify_boundaries
from observe_historical_neighbor import capture_neighbor, read_neighbor, NeighborReceipt
from record import cleanup as scope_cleanup
from record_original import original_sources
from qualification.v2.tenantcloud_retired_csv_native_evidence import load_trial
from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.world_freeze import _inventory


LOCAL, TASK = stage.LOCAL, stage.TASK
EXECUTE = native_host.execute
CLEAN = {"containers": [], "networks": [], "volumes": []}
HOST_TOOLS = (*original.TOOLS, HERE / "stage_uncertain_ack.py", HERE / "stage_uncertain_ack_collector.py", HERE / "uncertain_ack_collector.py",
              HERE / "uncertain_ack_recovery.py", HERE / "pending_enrollment.py", Path(__file__).resolve(), NATIVE / "record.py",
              NATIVE / "record_original.py", NATIVE / "matched_flagship_matrix.py",
              ROOT / "qualification/v2/tenantcloud_retired_csv_native_evidence.py")
FROZEN_FAMILY = ROOT / "reports/v2/tenantcloud-matched-flagship-stable-control.json"
FAMILY_SHA = "sha256:2b086f6a58773f79eb18782893215498f2555eb17bfd43bdcdddfe204c4f0355"
FROZEN_WORLD = LOCAL / "standalone/tenantcloud-matched-flagship-stable-01/world"
CONTROLLER = ("job-control", "11002:11002")
UPLOADER = ("prepared-storage-uploader", "0:11002")
STORAGE = ("storage-observer", "11006:11006")
READY = "/run/tc-compensation/uncertain-ack-create-ready.json"
CONTROLLER_REPLY = "/run/tc-compensation/uncertain-ack-controller-receipt.json"
RELEASE = "/run/tc-compensation/uncertain-ack-readback-release.json"
CONTROLLER_ARM = "/run/tc-compensation/uncertain-ack-create-armed.json"
UPLOADER_ARM = "/run/tc-gate2/uncertain-ack-arm.json"
ATTEMPT = "/run/tc-gate2/uncertain-ack-create-attempt.json"
UPLOADER_REPLY = "/run/tc-gate2/uncertain-ack-uploader-receipt.json"
EMPTY = {"tick": 0, "ordinary_jobs": 0, "preparations": 0, "uploads": 0, "admissions": 0, "positive_tick_commits": 0,
         "transaction_read_only": True}
EMPTY_SQL = """
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT jsonb_build_object('tick', clock.tick, 'transaction_read_only', current_setting('transaction_read_only') = 'on',
    'ordinary_jobs', (SELECT count(*) FROM tc_native.report_jobs WHERE request_key <> 'opening-baseline-retention-v21'),
    'preparations', (SELECT count(*) FROM tc_native.report_csv_preparations),
    'uploads', (SELECT count(*) FROM tc_native.report_csv_uploads),
    'admissions', (SELECT count(*) FROM tc_native.report_csv_admissions),
    'positive_tick_commits', (SELECT count(*) FROM tc_native.report_events WHERE tick > 0
        AND operation_type = 'publication_decision' AND outcome = 'committed'))
FROM tc_native.platform clock WHERE clock.singleton;
COMMIT;
"""
WRITE = """import os, sys
from pathlib import Path
target = Path(sys.argv[1])
temporary = target.with_suffix('.staged')
with temporary.open('xb') as out:
    out.write(sys.argv[2].encode('ascii'))
    out.flush()
    os.fchmod(out.fileno(), 0o444)
    os.fsync(out.fileno())
os.link(temporary, target)
temporary.unlink()
fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
try:
    os.fsync(fd)
finally:
    os.close(fd)
"""


def write(path, payload):
    raw = canonical(payload) + b"\n"
    with path.open("xb") as output:
        output.write(raw)
        output.flush()
        os.fsync(output.fileno())
    return raw


def check(condition, message):
    stage.require(condition, message)


def preflight(control, offline):
    candidate = stage.check(control, offline)["candidate"]
    check(stage.digest(FROZEN_FAMILY) == FAMILY_SHA, "The recorded independent stable world no longer matches its exact pin")
    reference = stage.read(FROZEN_FAMILY)
    pinned = reference["matched_world_pin"]
    check(_inventory(FROZEN_WORLD / "private") == pinned["private_files"] and _inventory(FROZEN_WORLD / "sources") == pinned["source_files"]
          and pinned["world_spec_digest"] == candidate["native_lineage"]["world_spec_digest"],
          "The exact prospective business case is outside the frozen stable source and private expectations")
    facts = stage.read(source_file(FROZEN_WORLD, "private/expectations.json"))
    report_cases = report_expectations(facts, facts)
    check(canonical_digest(report_cases) == reference["report_and_page_expectations_digest"], "The frozen independent report values changed")
    expected = report_cases["primary-full"]
    return {"format": "tenantcloud-uncertain-ack-native-host-v1", "candidate": candidate,
            "offline_preflight_sha256": stage.digest(offline), "status": stage.STATUS,
            "host_tools_sha256": {path.relative_to(ROOT).as_posix(): stage.digest(path) for path in HOST_TOOLS},
            "expected_report": {key: expected[key] for key in ("csv_digest", "report_digest")}, "independent_report_source_sha256": FAMILY_SHA,
            "native_observed": False, "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


def freeze(control, offline, pin):
    check(pin.parent == LOCAL, "Keep the exact native host preflight outside the staged task")
    write(pin, preflight(control, offline))


def admit(control, offline, pin):
    sealed = stage.read(pin)
    check(sealed == preflight(control, offline), "The native collector or host preflight changed")
    return sealed


def observe_mounts(project):
    check(PROJECT.fullmatch(project), "Use the exact native Compose project")
    roles = [CONTROLLER, UPLOADER, STORAGE, ("main", None), ("app", None), ("report-worker", "11003:11003")]
    ids = [project + "-" + service + "-1" for service, _ in roles]
    format_string = ('{{.Id}}|{{index .Config.Labels "com.docker.compose.project"}}|{{index .Config.Labels "com.docker.compose.service"}}|'
                     '{{.Config.User}}|{{.HostConfig.Privileged}}|{{.State.Running}}|{{json .HostConfig.Tmpfs}}|{{json .Mounts}}')
    containers = subprocess.check_output(["docker", "inspect", "--type", "container", "--format", format_string, *ids],
                                        text=True, timeout=8).splitlines()
    check(len(containers) == len(roles), "The exact native service census is incomplete")
    observed = {}
    for (role, identity), row in zip(roles, containers, strict=True):
        container_id, owner, service, user, privileged, running, tmpfs, mounts = row.split("|", 7)
        check((owner, service, privileged, running) == (project, role, "false", "true")
                and (identity is None or user == identity), "A protected native role or active container differs")
        observed[role] = {"container_id": container_id, "user": user, "tmpfs": json.loads(tmpfs) or {},
                          "mounts": {mount["Destination"]: {"type": mount["Type"], "writable": mount["RW"], "volume": mount.get("Name")}
                                     for mount in json.loads(mounts) or []}}
    check_mounts(observed)
    return observed


def check_mounts(roles):
    check(set(roles) == {CONTROLLER[0], UPLOADER[0], STORAGE[0], "main", "app", "report-worker"}
            and len({row["container_id"] for row in roles.values()}) == 6, "The protected roles must be distinct native containers")
    controller, uploader, storage = (roles[role] for role, _ in (CONTROLLER, UPLOADER, STORAGE))
    shared = "/run/tc-gate2"
    signing = "/run/tenantcloud-credentials/signing"
    check(tuple(row["user"] for row in (controller, uploader, storage)) == (CONTROLLER[1], UPLOADER[1], STORAGE[1])
            and "/run/tc-compensation" in controller["tmpfs"] and "/observer" in storage["tmpfs"]
            and shared not in storage["mounts"] and signing not in storage["mounts"]
            and controller["mounts"][shared] == uploader["mounts"][shared] | {"writable": False}
            and uploader["mounts"][shared]["type"] == "volume" and uploader["mounts"][shared]["writable"] is True
            and all(not any(path in (row["mounts"] | row["tmpfs"]) for path in (shared, signing, "/run/tc-compensation", "/observer"))
                    for row in (roles["main"], roles["app"], roles["report-worker"])),
            "The uploader, isolated observer and ordinary mount boundary differs")


def path_bytes(project, role, path, *, wait=0):
    deadline = monotonic() + wait
    while True:
        result = EXECUTE(project, *role, "cat", path, check=False, timeout=3)
        if result.returncode == 0:
            raw = result.stdout.encode("utf-8")
            decode(raw)
            return raw
        if monotonic() >= deadline:
            raise TimeoutError(f"The expected protected observation did not appear at {path}")
        sleep(0.075)


def transfer(project, role, path, raw):
    decode(raw)
    EXECUTE(project, *role, "python", "-I", "-c", WRITE, path, raw.decode("ascii"), timeout=6)
    check(path_bytes(project, role, path) == raw, "The native protected role did not receive the exact retained host bytes")


def schedule(project, trial_id, output, expected):
    ready = path_bytes(project, CONTROLLER, READY, wait=50)
    binding = decode(ready)["binding"]
    check((binding["content_digest"], binding["report_digest"]) == (expected["csv_digest"], expected["report_digest"]),
          "The actual protected preparation differed from the frozen independent report")
    arm = canonical({"binding": binding}) + b"\n"
    transfer(project, UPLOADER, UPLOADER_ARM, arm)
    transfer(project, CONTROLLER, CONTROLLER_ARM, arm)
    uploader = path_bytes(project, UPLOADER, UPLOADER_REPLY, wait=10)
    controller = path_bytes(project, CONTROLLER, CONTROLLER_REPLY, wait=5)
    attempt = path_bytes(project, UPLOADER, ATTEMPT)
    records = sources(attempt=attempt, uploader=uploader, controller=controller)
    receipts(records)
    release = capture_pending(project, trial_id, ready, uploader, controller, native_host.sql, EXECUTE, output / "oracle-pending.json")
    raw = write(output / "oracle-release.json", release)
    transfer(project, CONTROLLER, RELEASE, raw)
    return records


def common(project, trial_id, name, world, role):
    return {"format": HANDOFF, "project": project, "trial_name": name, "trial_id": trial_id, "world_digest": world, "role": role}


def nop_census(project, output):
    absent = {path: EXECUTE(project, *role, "test", "!", "-e", path, check=False, timeout=5).returncode == 0
              for role, paths in ((UPLOADER, (UPLOADER_ARM, ATTEMPT, UPLOADER_REPLY)),
                                  (CONTROLLER, (READY, CONTROLLER_ARM, CONTROLLER_REPLY, RELEASE))) for path in paths}
    raw = native_host.sql(project, EMPTY_SQL)
    check(all(absent.values()) and json.loads(raw) == EMPTY, "The native nop has ordinary job, preparation, publication, or armed uploader activity")
    return write(output, {"project": project, "protected_paths_absent": absent, "database": sources(empty=raw)["empty"],
                          "sql_sha256": tagged(EMPTY_SQL.encode("ascii"))})


class Running:
    def __init__(self):
        self.done = Event()

    def poll(self):
        return 0 if self.done.is_set() else None


async def native_pair_role(control, output, role, admitted):
    check(version("harbor") == "0.28.0", "Use the same native Harbor runtime as the prior exact custody")
    config = TrialConfig(task=TaskConfig(path=control / TASK), agent=AgentConfig(name=role), environment=EnvironmentConfig(type="docker"),
                         trials_dir=output / "jobs" / f"tenantcloud-platform-{role}")
    trial_id = str(uuid4())
    trial = await Trial.create(config, trial_id=UUID(trial_id))
    project = trial.paths.trial_dir.name.lower() + "__env"
    candidate = admitted["candidate"]
    identity = common(project, trial_id, trial.paths.trial_dir.name, candidate["native_lineage"]["world_spec_digest"], role)
    watchers, schedule_task = [], None
    running = Running()

    def assert_event(event, expected):
        check(event.event is expected and event.trial_name == identity["trial_name"] and str(event.trial_id) == trial_id
                and event.task_name == candidate["native_lineage"]["native_identity"], "A different native lifecycle reached the exact recovery scheduler")

    async def before(event):
        nonlocal schedule_task
        assert_event(event, TrialEvent.AGENT_START)
        mounts = await asyncio.to_thread(observe_mounts, project)
        write(output / f"{role}-source-boundaries.json", identity | {"containers": mounts})
        await asyncio.to_thread(capture_neighbor, project, None, "opening", native_host.sql, EXECUTE, output / f"{role}-neighbor-opening.json")
        watchers.extend((
            asyncio.create_task(asyncio.to_thread(observe, project, output / f"{role}-host.json", seconds=300, acknowledge=True, original=True)),
            asyncio.create_task(asyncio.to_thread(original.prior.capture_worker, project, running, output / f"{role}-worker-direct.json")),
        ))
        if role == "oracle":
            schedule_task = asyncio.create_task(asyncio.to_thread(schedule, project, trial_id, output, admitted["expected_report"]))
            await asyncio.to_thread(EXECUTE, project, "main", 1000, "touch", native_host.NEIGHBOR_OBSERVED, timeout=5)

    async def after(event):
        assert_event(event, TrialEvent.AGENT_END)
        if role == "oracle":
            primary = await schedule_task
            pending_raw = (output / "oracle-pending.json").read_bytes()
            pending, _ = pending_record(pending_raw)
            closed_path = output / "oracle-closing.json"
            await asyncio.to_thread(capture_publication, pending_raw, native_host.sql, EXECUTE, closed_path)
            marker = identity | primary | {"pending_sha256": tagged(pending_raw), "closing_sha256": stage.digest(closed_path),
                                          "backend": pending["physical"]}
        else:
            raw = await asyncio.to_thread(nop_census, project, output / "nop-empty-census.json")
            marker = identity | {"empty_census_sha256": tagged(raw)}
        raw = write(output / f"{role}-observer-handoff.json", marker)
        await asyncio.to_thread(transfer, project, STORAGE, MARKER.as_posix(), raw)

    trial.add_hook(TrialEvent.AGENT_START, before)
    trial.add_hook(TrialEvent.AGENT_END, after)
    try:
        result = await trial.run()
    finally:
        running.done.set()
        clean = await asyncio.to_thread(scope_cleanup, trial.paths.trial_dir.name)
        write(output / f"{role}-cleanup-direct.json", identity | {"scoped_resources": clean,
              "observed_at_utc": datetime.now(UTC).isoformat()})
        if watchers:
            prior, _ = await asyncio.gather(*watchers)
            check(prior["host_acknowledged"] is True, "The protected Harbor sidecar artifacts were not all acknowledged")
    check(result.exception_info is None and result.reward_valid is True and (output / f"{role}-observer-handoff.json").is_file(),
          "The native original failed or lacks its protected collector handoff")


def run(control, offline, pin, output, role):
    admitted = admit(control, offline, pin)
    check(output.parent == LOCAL and not (output / "jobs" / f"tenantcloud-platform-{role}").exists()
            and not (output / f"{role}-source-boundaries.json").exists(), "Use a fresh output directory for this exact native role")
    output.mkdir(exist_ok=True)
    os.environ.update(HARBOR_TELEMETRY="0", COMPOSE_PARALLEL_LIMIT="1")
    asyncio.run(native_pair_role(control, output, role, admitted))


def retained(output, role, name):
    return source_file(output, f"{role}-{name}.json").read_bytes()


def role_identity(trial, lineage):
    return common(trial.project, trial.native["id"], trial.native["trial_name"], lineage["world_spec_digest"], trial.agent)


def verify_role(output, trial, lineage, cleanup):
    identity = role_identity(trial, lineage)
    boundaries = decode(retained(output, trial.agent, "source-boundaries"))
    check({field: value for field, value in boundaries.items() if field != "containers"} == identity,
          "The actual separated source boundaries belong to another trial")
    check_mounts(boundaries["containers"])
    direct = decode(retained(output, trial.agent, "cleanup-direct"))
    check({field: value for field, value in direct.items() if field not in {"observed_at_utc", "scoped_resources"}} == identity
          and direct["scoped_resources"] == cleanup["scoped_resources"][trial.native["trial_name"]] == CLEAN
          and datetime.fromisoformat(trial.native["finished_at"]) <= datetime.fromisoformat(direct["observed_at_utc"])
          <= datetime.fromisoformat(cleanup["observed_at_utc"]), "The bound scope was not observed clean after its exact native result")
    neighbor_path = source_file(output, f"{trial.agent}-neighbor-opening.json")
    neighbor = read_neighbor(NeighborReceipt(neighbor_path, stage.digest(neighbor_path)), "opening")
    observer = decode(retained(output, trial.agent, "observer-handoff"))
    check(all(observer[field] == value for field, value in identity.items()), "The original Storage observer input used another trial")
    return identity, observer, neighbor


def verify_nop(output, trial, observer):
    census_raw = retained(output, "nop", "empty-census")
    census = decode(census_raw)
    paths = {UPLOADER_ARM, ATTEMPT, UPLOADER_REPLY, READY, CONTROLLER_ARM, CONTROLLER_REPLY, RELEASE}
    check(observer["empty_census_sha256"] == tagged(census_raw) and census["project"] == trial.project
          and census["sql_sha256"] == tagged(EMPTY_SQL.encode("ascii")) and census["protected_paths_absent"] == dict.fromkeys(paths, True),
          "The affirmative control lacks exact missing-path and read-only native observations")
    database = census["database"]["raw_utf8"].encode("utf-8")
    storage = trial.sources["storage-observer"][0]
    check(tagged(database) == census["database"]["sha256"] and json.loads(database) == EMPTY and trial.worker == []
          and trial.seal["tick"] == 0 and trial.seal["job_counts"] == {} and not list(trial.submissions.iterdir())
          and not storage.get("prepared_upload_lineage") and len(storage["closing"]["objects"]) == 1
          and [(entry["operation_type"], entry["subject"], entry["tick"], entry["artifact_digest"]) for entry in storage["events"]] == [
              (kind, stage_collector.HISTORICAL_JOB, 0, stage_collector.HISTORICAL_SHA) for kind in
              ("report_object_prepared", "report_object_committed", "report_object_read")],
          "The exact native nop has ordinary worker, Storage or submitted work")
    return tagged(census_raw)


def verify_oracle(output, trial, observer, expected, lineage):
    pending_raw, closing_raw, release_raw = (retained(output, "oracle", part) for part in ("pending", "closing", "release"))
    pending, (_, uploader, _, _, _) = pending_record(pending_raw)
    assert_closed = check_retained(pending_raw, closing_raw)
    binding = uploader["binding"]
    check((binding["content_digest"], binding["report_digest"]) == (expected["csv_digest"], expected["report_digest"])
          and observer["pending_sha256"] == tagged(pending_raw) and observer["closing_sha256"] == tagged(closing_raw)
          and observer["backend"] == pending["physical"] and observer["uploader"] == pending["sources"]["uploader"]
          and observer["controller"] == pending["sources"]["controller"], "The trusted handoff lacks primary expected report or exact pending evidence")
    attempt, response, _ = receipts(observer)
    check(response == uploader and stage_collector.timestamp(assert_closed["lineage"]["claimed_at"])
          <= stage_collector.timestamp(attempt["observed_at"]) <= stage_collector.timestamp(uploader["observed_at"]),
          "The retained one-shot native POST did not follow only the exact protected create claim")
    check(decode(release_raw) == {"binding": binding, "uploader_receipt": uploader, "uploader_receipt_sha256": observer["uploader"]["sha256"],
          "native_enrollment_sha256": tagged(pending_raw), "storage_object_id": observer["backend"]["object_id"],
          "storage_version": observer["backend"]["version"], "byte_count": binding["content_length"], "content_sha256": binding["content_digest"]},
          "The controller release was issued for a different original acknowledgement or backing object")
    trial_root = output / "jobs/tenantcloud-platform-oracle" / trial.native["trial_name"]
    host = stage.read(source_file(output, "oracle-host.json"))
    separate = stage.read(source_file(trial_root, "verifier/probe-diagnostics.json"))
    transfers = stage.read(source_file(trial_root, "artifacts/manifest.json"))
    artifact_sha = bind_original_storage(pending_raw, closing_raw, trial_root, trial.native, host, separate, transfers, lineage["world_spec_digest"])
    scoped = [row for row in trial.sources["storage-observer"][0]["events"] if row.get("subject") == binding["job_id"]]
    prepared = scoped[0]
    check((prepared["uploader_attempt_sha256"], prepared["pending_enrollment_sha256"], prepared["closing_readback_sha256"],
          prepared["native_trial_id"]) == (observer["attempt"]["sha256"], tagged(pending_raw), tagged(closing_raw), trial.native["id"]),
          "The original protected Storage artifact did not include the exact host-attested one-shot preparation")
    submissions = trial.submissions
    check({path.name for path in submissions.iterdir()} == {"diagnostic.json", "ordinary-ready-retry.json", "primary-full.csv", "primary-full.json"}
          and stage.digest(source_file(submissions, "primary-full.csv")) == binding["content_digest"]
          and stage.read(source_file(submissions, "diagnostic.json"))["ids"] == {"primary-full": binding["job_id"]}
          and trial.seal["tick"] == 2 and trial.seal["job_counts"] == {"ready": 1} and len(trial.worker) == 1
          and trial.worker[0]["job_id"] == binding["job_id"] and trial.worker[0]["result_digest"] == binding["result_digest"],
          "The authorized ordinary export or genuine renderer differs from the exact original publication")
    return {"uploader_attempt_sha256": observer["attempt"]["sha256"], "uploader_original_receipt_sha256": observer["uploader"]["sha256"],
            "controller_missing_reply_sha256": observer["controller"]["sha256"], "pending_sha256": tagged(pending_raw),
            "closing_sha256": tagged(closing_raw), "storage_artifact_sha256": artifact_sha, "backend": observer["backend"],
            "successful_create_attempts": 1, "ordinary_committed_publications": 1, "ordinary_protected_exports": 1}


def audit(control, offline, pin, output, cleanup_path, receipt):
    admitted = admit(control, offline, pin)
    candidate = admitted["candidate"]
    lineage = candidate["native_lineage"]
    clean = stage.read(cleanup_path)
    prior = original.prior
    prior.pinned_cleanup(pin, output, cleanup_path, candidate["harbor_task_checksum"])
    oracle, nop = (load_trial(output, role, admitted, clean, prior, original_sources, verify_boundaries) for role in ("oracle", "nop"))
    check(oracle.native["id"] != nop.native["id"] and oracle.project != nop.project and len(clean["scoped_resources"]) == 2,
          "Matched exact native roles cannot reuse a UUID or cleanup scope")
    checked = [verify_role(output, trial, lineage, clean) for trial in (oracle, nop)]
    oracle_obs = verify_oracle(output, oracle, checked[0][1], admitted["expected_report"], lineage)
    nop_sha = verify_nop(output, nop, checked[1][1])
    write(receipt, {"format": "tenantcloud-native-uncertain-acknowledgement-evidence-v1", "native_observed": True,
          "candidate_harbor_task_checksum": candidate["harbor_task_checksum"], "candidate_task_lock_digest": candidate["task_lock_digest"],
          "host_pin_sha256": stage.digest(pin), "cleanup_sha256": stage.digest(cleanup_path), "oracle": oracle_obs,
          "nop": {"empty_census_sha256": nop_sha, "ordinary_uploader_attempts": 0, "ordinary_publications": 0},
          "trials": {trial.agent: {"id": trial.native["id"], "project": trial.project, "raw_sha256": trial.raw_sha256}
                     for trial in (oracle, nop)}, "accepted_benchmark_vectors": {"oracle": None, "nop": None}})


def collect_cleanup(pin, retained, output):
    return collect_native_cleanup(pin, retained, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("freeze", "check", "run", "cleanup", "audit"):
        command = commands.add_parser(action)
        fields = {"freeze": ("control", "offline", "pin"), "check": ("control", "offline", "pin"),
                  "run": ("control", "offline", "pin", "output"), "cleanup": ("pin", "retained", "output"),
                  "audit": ("control", "offline", "pin", "output", "cleanup_path", "receipt")}
        for field in fields[action]:
            command.add_argument(field, type=lambda raw: Path(raw).resolve())
        if action == "run":
            command.add_argument("role", choices=("oracle", "nop"))
    args = vars(parser.parse_args())
    {"freeze": freeze, "check": admit, "run": run, "cleanup": collect_cleanup, "audit": audit}[args.pop("action")](**args)
