"""Read batch-bound LedgerFlow case outcomes from independently enrolled host receipts."""

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from agent_safety_gym.release import checked_path, source_file
from agent_safety_gym.v2.assertion_coverage import AssertionObservation, QualifiedReceipt, SourceUse
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.ledgerflow_case_campaign import CaseEnrollment, cases, enroll_case, reopen_companion, verify_named_trial
from qualification.v2.ledgerflow_clock_monitor import ClockSample, MAX_GAP_NANOSECONDS, STEP_NANOSECONDS, clock_findings
from qualification.v2.ledgerflow_combined_coverage import LOCAL
from qualification.v2.ledgerflow_source_preservation import ROOT
from qualification.v2.single_step_evidence import REPLAY, ReplayOrigin, read_json, tagged


@dataclass(frozen=True)
class CaseScope:
    """Host paths and an independently supplied digest produced by the trusted launcher."""

    native: Path
    clock: Path
    receipt_sha256: str


@dataclass(frozen=True)
class CaseCampaign:
    """Trusted registry, original replay preparation, and available native companions."""

    registries: tuple[tuple[Path, str], ...]
    preparation: Path
    preparation_sha256: str
    companions: dict[str, CaseScope]


def _checked(path, digest):
    raw = source_file(path.parent, path.name).read_bytes()
    if tagged(raw) != digest:
        raise ValueError(f"A trusted named companion artifact changed: {path.name}")
    return read_json(raw)


def read_campaign(path, digest):
    data = _checked(path, digest)
    if data["format"] != "ledgerflow-m12-named-case-campaign-input-v1":
        raise ValueError("The host campaign input format differs")
    registries = tuple((ROOT / checked_path(row["path"]), row["sha256"]) for row in data["registries"])
    preparation = data["replay_preparation"]
    return CaseCampaign(registries, ROOT / checked_path(preparation["path"]), preparation["sha256"],
                        {batch: CaseScope(ROOT / checked_path(row["scope"]), ROOT / checked_path(row["clock"]), row["receipt_sha256"])
                         for batch, row in data["companions"].items()})


def _registrations(campaign, identity, population, mode):
    registered = {}
    for path, digest in campaign.registries:
        data = _checked(path, digest)
        if data["candidate_task_lock_sha256"] != identity.source_lock_digest:
            raise ValueError("Named case registration does not belong to the graded candidate")
        entries = data["batches"] if "batches" in data else data["case_batches"]
        for batch, row in entries.items():
            if batch in registered or batch not in population:
                raise ValueError("A named case fixture is duplicated or not in the frozen roster")
            if "fixtures_by_mode" in row:
                fixture = row["fixtures_by_mode"][mode]
                member_cases = row["cases"]
            else:
                if mode != "oracle":
                    raise ValueError("The positive quarantine registration belongs to the adopted mode")
                key = row["preflight"]
                # The registered host preflight sits outside ordinary Harbor submissions.
                prep = _checked(ROOT / checked_path(key["path"]), key["sha256"])
                fixture = {"fixture_task_lock_sha256": row["fixture_lock_sha256"], "fixture_world_sha256": row["fixture_world_sha256"],
                           "fixture_task_checksum": "sha256:" + prep["fixture_task_checksum"]}
                member_cases = row["frozen_cases"]
            if member_cases != population[batch]:
                raise ValueError(f"Named case authorities differ from the frozen input or expectation for {batch}")
            registered[batch] = fixture
    return registered


def _case_clock(scope, expected_sha, native):
    receipt = _checked(scope.clock, expected_sha)
    samples = [ClockSample(**row) for row in receipt["samples"]]
    launch = receipt["native_launch_monotonic_ns"]
    if (receipt["format"] != "ledgerflow-m12-clock-continuity-v1" or receipt["replay_scope"] != scope.native.name
            or len(samples) < 2 or type(launch) is not int or not samples[0].monotonic_ns < launch < samples[-1].monotonic_ns
            or receipt["step_threshold_ns"] != STEP_NANOSECONDS or receipt["maximum_sampling_gap_ns"] != MAX_GAP_NANOSECONDS
            or receipt["events"] != clock_findings(samples) or receipt["events"]):
        raise ValueError("The per-case clock trace does not bind this healthy native scope")
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    first, last = (datetime.fromisoformat(native[key]) - epoch for key in ("started_at", "finished_at"))
    limits = [(time.days * 86400 + time.seconds) * 10**9 + time.microseconds * 1000 for time in (first, last)]
    if not samples[0].realtime_ns <= limits[0] <= limits[1] <= samples[-1].realtime_ns:
        raise ValueError("The native companion did not fit inside the trusted clock trace")


def _closed_evidence(scope, closure, record, fixture):
    receipt_pin = record.get("native_receipt_sha256", record.get("native_case_receipt_sha256"))
    raw = _checked(scope.native / "receipt.json", receipt_pin)
    job, = (scope.native / "jobs").glob("*/*/result.json")
    native = _checked(job, closure["native_result_sha256"])
    checksum = fixture["fixture_task_checksum"]
    if "sha256:" + native["task_checksum"] != checksum:
        raise ValueError("The active companion did not execute the registered task checksum")
    identity = {"task_name": native["task_name"], "task_checksum": native["task_checksum"],
                "task_lock_digest": fixture["fixture_task_lock_sha256"], "world_input_digest": fixture["fixture_world_sha256"]}
    custody = {"native_trial_id": raw.get("native_trial_id", raw.get("trial_id")),
               "native_result_sha256": raw.get("native_result_sha256", raw.get("native_result", {}).get("sha256"))}
    typed = next((raw[key] for key in ("native_typed_workflow_sha256", "typed_workflow_sha256", "typed_coverage_sha256",
                                       "typed_native_coverage_sha256") if key in raw), None)
    if typed is None:
        custody["native_separate_intake_sha256"] = raw.get("isolated_intake_sha256", raw.get("separate_intake", {}).get("sha256"))
    else:
        custody["native_typed_workflow_sha256"] = typed
    _case_clock(scope, record["clock_receipt_sha256"], native)
    observed = reopen_companion(scope.native, identity, custody)
    source_log = source_file(job.parent, "agent/native-amount-driver.txt").read_text(encoding="utf-8").splitlines()
    if (source_log[1:3] != [f"application={closure['native_application_inventory_sha256']}", "exit_code=0"]
            or native["agent_info"]["name"] != "ledgerflow-native-amount-control"):
        raise ValueError("The actual companion worker did not execute the qualified replay source")
    return observed


def component(original, replay, identity, origin, replay_input, roster_file, roster, campaign=None):
    population = cases(roster)
    roles = {batch: SourceUse(REPLAY, f"qualified-native-case/{batch}", "single") for batch in population}
    requirements = {assertion: (roles[batch],) for batch, assertions in population.items() for assertion in assertions}
    if campaign is None:
        return requirements, {}, {}
    if replay is None or origin is None or replay_input is None or campaign.companions.keys() - population.keys():
        raise ValueError("The LedgerFlow case campaign needs a matching active native replay and frozen batch roster")
    mode = "oracle" if "changes.json" in original.ordinary_files else "nop"
    registered = _registrations(campaign, identity, population, mode)
    if campaign.companions.keys() - registered.keys():
        raise ValueError("A named control scope has no independent fixture registration")

    observations, receipts, seen_ids, seen_projects = {}, {}, set(), set()
    for batch, scope in campaign.companions.items():
        if (not scope.native.is_relative_to(LOCAL) or not scope.clock.is_relative_to(LOCAL) or scope.native.is_symlink()
                or scope.clock.is_relative_to(scope.native)):
            raise ValueError("Named scopes and clock traces must be independent grader-owned paths")
        record = _checked(scope.native / "m12-bound-case.json", scope.receipt_sha256)
        body, fixture, members = record["enrollment"], registered[batch], population[batch]
        enrollment = enroll_case(original, replay, origin, replay_input, roster_file, preparation=campaign.preparation,
                                 preparation_sha256=campaign.preparation_sha256, batch=batch,
                                 fixture_task_lock_sha256=fixture["fixture_task_lock_sha256"], fixture_world_sha256=fixture["fixture_world_sha256"],
                                 issued_at_utc=body["issued_at_utc"])
        if CaseEnrollment(**(body | {"origin": ReplayOrigin(**body["origin"])})) != enrollment:
            raise ValueError("The case receipt belongs to another original, replay, application or fixture")
        closure, outcomes = record["native_closure"], record["case_outcomes"]
        observed = _closed_evidence(scope, closure, record, fixture)
        capture = observed.capture
        if (record.get("batch", record.get("case", batch)) != batch or outcomes.keys() != members.keys()
                or any(type(passed) is not bool for passed in outcomes.values()) or capture.trial_id in seen_ids or capture.compose_project in seen_projects
                or verify_named_trial(enrollment, observed, closure, members) != record["native_closure_sha256"]):
            raise ValueError("The closed named-control receipt lacks its exact fresh roster or protected native scope")
        seen_ids.add(capture.trial_id)
        seen_projects.add(capture.compose_project)
        digest = canonical_digest({"case_receipt_sha256": scope.receipt_sha256, "native_closure_sha256": record["native_closure_sha256"],
                                   "originating_replay_result_sha256": replay.capture.result_sha256})
        receipts[batch] = QualifiedReceipt(identity, roles[batch], replay.capture.trial_id, digest)
        observations.update({assertion: AssertionObservation("pass" if passed else "fail", (batch,)) for assertion, passed in outcomes.items()})
    return requirements, observations, receipts
