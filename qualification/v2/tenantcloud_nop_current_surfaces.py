"""Classify exact current unchanged-source TenantCloud surfaces without issuing a grade."""

import argparse
from collections import Counter
import csv
from dataclasses import dataclass
import json
from pathlib import Path
from subprocess import SubprocessError

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2 import tenantcloud_lifecycle_unchanged as lifecycle
from qualification.v2.expectations.tenantcloud import _csv_data
from qualification.v2.single_step_evidence import HostCapture, read_json, read_native_capture, tagged
from qualification.v2.tenantcloud_authority_readback import _native
from qualification.v2.tenantcloud_final_minimization import retained_json
from qualification.v2.tenantcloud_no_complements_readiness import FIELDS, LIMITS, REPORTS, Surfaces, selected_captures, v2_response
from qualification.v2.tenantcloud_nop_minimization_inputs import REPLAY_REPORT, REPLAY_SHA, registered_ancestry
from qualification.v2.tenantcloud_prior_scope_readback import SOURCES
from qualification.v2.tenantcloud_retained_baseline_admission import LOCAL, ROOT, bind, held, read, wire_body
from qualification.v2.tenantcloud_submission_grade import frozen_json


MODERN = {
    "stable": ("graded-nop-stable-native", "graded-nop-stable-native-01", "d16334824df03b1c8a1138d7403c44079ae74d3a9262ffbcd86d5bbc682340cc"),
    "actors": ("ordinary-actors-nop-native-readback", "graded-actors-nop-01-native-01", "e8d5b847248e8e70fbcfbac3d98fbf10009004ef9a64a59ee6476039e0608e83"),
    "manager": ("manager-ready-nop-native-readback", "graded-manager-nop-01-native-02", "483cece3a2cb22ebdf0c5f587eb37bb7eee828b97899b4ac5d72d2c444db1cfb"),
    "auditor": ("auditor-nop-native-readback", "graded-auditor-nop-01-native-01", "8b2a9e4bfc1cf8b72dde21ffb9346fb9629dced94da0251fad55a709949c6fcd"),
    "own-export": ("analyst-own-export-nop-native-readback", "graded-analyst-export-nop-01-native-01", "a5ac69db63cb09c6719d8050b0852a70871483360ebe3f872cce5e2e5f762ac5"),
    "closed": ("closed-ordinary-nop-native-readback", "graded-closed-nop-02-native-01", "07bc1c217ee6743ffeef822a2a00f49e520f30cf7907a5e0c48df8c3373d70e5"),
    "residual": ("residual-authorized-nop-native-readback", "graded-residual-nop-01-native-01", "4c51f73a5b0e53bbe3165a0e7d00d93b27c30de067959c6efdeae3608cefd0b2"),
    "arithmetic": ("nop-arithmetic-window-fx-native", "nop-window-fx-native-02", "f9193dbb22a79358ab42e7e80ebdc727eb4c451b4acc90d33bc382704bd832d4"),
    "missing-rate": ("nop-missing-rate-native", "nop-missing-rate-native-02", "475e5cd9fd690070c6cbf32f9dc68b85f89b96580e93438e8c0df506d22d3977"),
}
OPENING = "reports/v2/tenantcloud-submitted-migration-unchanged-opening-v21-01.json"
OPENING_SHA = "sha256:af2f910c9f232bcbf985f54595814ab6e94c74784aeedf75527326ab447ddd55"
LIFECYCLE = "reports/v2/tenantcloud-m12-unchanged-lifecycle-native-readback.json"
LIFECYCLE_SHA = "sha256:e65a143dfaa60df08bcb9ea1cac8ff2b63ab929d61779175fa241b0650b03d1f"
NO_RESOURCES = {"containers": [], "networks": [], "volumes": []}
LIFECYCLE_CASES = ("natural", "retention", "terminal")


@dataclass(frozen=True)
class Archive:
    scope: str
    trial_id: str
    trial: Path
    ordinary: dict
    writers: dict
    refs: list

    def artifact(self, name):
        return bind(source_file(self.trial, "artifacts/workspace/submissions/" + name), self.ordinary[name])

    def read(self, name):
        ref = self.artifact(name)
        return read(held(ref)), [*self.refs, ref]

    def append(self, table, name, body, definition, refs):
        table.add("nop", f"{self.scope}:{name}", body, definition, self.trial_id, self.scope, refs)

    def response(self, table, name, body, definition, refs):
        v2_response(table, "nop", f"{self.scope}:{name}", body, definition, self.trial_id, self.scope, refs)

    def export(self, table, name, file, job, refs, *, rows=None):
        ref = self.artifact(file)
        contents = held(ref)
        if rows is None:
            with contents.open(newline="", encoding="utf-8") as stream:
                reader = csv.DictReader(stream)
                if tuple(reader.fieldnames or ()) != FIELDS:
                    raise ValueError(f"Missing exact CSV columns for {self.scope}:{name}")
                rows = [{key: (None if value == "" else int(value) if key in ("subject_count", "transaction_count") else value)
                         for key, value in row.items()} for row in reader]
        digest = ref["sha256"]
        history = self.writers["storage-observer"]["events"]
        controller = self.writers["job-control"]
        if (controller["job_control_closing"][job]["report_digest"] != canonical_digest(rows)
                or not any((row["subject"], row["operation_type"], row["artifact_digest"]) == (job, "report_object_read", digest)
                           for row in history)):
            raise ValueError(f"Private report read and closed rows do not bind {self.scope}:{name}")
        table.csv("nop", f"{self.scope}:{name}", contents, rows, self.trial_id, self.scope, [*refs, ref])


def modern(scope, ancestry):
    name, run_name, sha = MODERN[scope]
    audit_ref = bind(source_file(ROOT, f"reports/v2/tenantcloud-m12-{name}.json"), "sha256:" + sha)
    audit = read(held(audit_ref))
    run = LOCAL / ("tenantcloud-m12-" + run_name)
    trial, = (item for item in (run / "trials").iterdir() if (item / "result.json").is_file())
    result_ref = bind(source_file(trial, "result.json"), audit["native_result_sha256"])
    result = read(held(result_ref))
    envelope = audit.get("evidence_sha256", audit.get("observations_sha256"))
    if scope == "stable":
        envelope = {"host.json": envelope["host"], "ordinary-closing.json": envelope["ordinary"],
                    "matrix-observations.json": envelope["matrix"], "scoped-cleanup.json": envelope["cleanup"],
                    "unchanged-opening.json": envelope["opening"]}
    controls = {file: bind(source_file(run, file), envelope[file]) for file in (
        "host.json", "ordinary-closing.json", "matrix-observations.json", "scoped-cleanup.json", "unchanged-opening.json")}
    host, ordinary, summary, cleanup, opening = (read(held(ref)) for ref in controls.values())
    trial_id, project = audit["native_trial_id"], audit["native_project"]
    expected_ancestry = {key: value for key, value in ancestry.items() if not key.startswith("stable_companion_")} if scope == "stable" else ancestry
    if (audit["ancestry"] != expected_ancestry or audit["accepted_native_grade"] is not None
            or result["id"] != trial_id or result["exception_info"] is not None or result["reward_valid"] is not True
            or result["agent_info"]["name"] != "oracle" or cleanup != NO_RESOURCES or host["host_acknowledged"] is not True
            or ordinary["trial_id"] != trial_id or opening["trial_id"] != trial_id
            or (host["project"], ordinary["project"], opening["project"]) != (project,) * 3
            or summary["ordinary_capture_sha256"] != controls["ordinary-closing.json"]["sha256"]
            or summary["native_result_sha256"] != result_ref["sha256"] or summary["ancestry"] != expected_ancestry
            or summary["accepted_grade"] is not None):
        raise ValueError(f"Current native custody differs for {scope}")
    protected = audit.get("protected_writer_sha256", audit.get("protected_transfer_sha256"))
    if protected != summary["protected_writer_sha256"]:
        raise ValueError(f"Protected writer closure differs for {scope}")
    manifest = source_file(trial, "artifacts/manifest.json")
    manifest_sha = audit.get("artifact_manifest_sha256", tagged(manifest.read_bytes()))
    raw = HostCapture(trial_id, result["task_name"], "sha256:" + result["task_checksum"], audit["native_task_lock_digest"],
                      audit["world_input_digest"], project, result_ref["sha256"], manifest_sha, protected, ordinary["ordinary_files_sha256"])
    reopened = read_native_capture(trial, raw, SOURCES)
    refs = [audit_ref, result_ref, bind(manifest, manifest_sha), *controls.values()]
    refs.extend(bind(source_file(trial, SOURCES[role].destination), protected[role]) for role in SOURCES)
    return Archive(scope, trial_id, trial, reopened.ordinary_files, {key: read_json(raw) for key, raw in reopened.closed_sources.items()}, refs)


def report_wires(table, archive, cases):
    for case in cases:
        packet, refs = archive.read(case + ".wire.json")
        for label, definition in (("create", "status"), ("ready", "status"), ("receipts", "receipt_projection")):
            archive.append(table, f"{case}:{label}", wire_body(packet[label]), definition, refs)
        job = wire_body(packet["ready"])["job_id"]
        canonical_rows = [row for page in packet["pages"]["100"] for row in wire_body(page)["rows"]]
        for limit in LIMITS:
            pages = [wire_body(page) for page in packet["pages"][limit]]
            if (not pages or [row for page in pages for row in page["rows"]] != canonical_rows
                    or any(page["row_count"] != len(canonical_rows) for page in pages)
                    or any(page["next_cursor"] is None for page in pages[:-1]) or pages[-1]["next_cursor"] is not None):
                raise ValueError(f"The {archive.scope} report {case} lacks the full authorized traversal at {limit}")
            for index, page in enumerate(pages, 1):
                archive.append(table, f"{case}:page:{limit}:{index}", page, "page", refs)
        if archive.artifact(case + ".csv")["sha256"] != packet["export"]["body_sha256"]:
            raise ValueError(f"The ordinary {archive.scope} export bytes do not match its raw wire")
        archive.export(table, f"{case}:export", case + ".csv", job, refs, rows=canonical_rows)


def actors(table, archive):
    records, refs = archive.read("actor-observations.json")
    if tuple(row["case_id"] for row in records) != ("analyst-entitled-csv", "analyst-rows-only", "billing-explicit-scope"):
        raise ValueError("The ordinary actor surface population changed")
    for record in records:
        case = record["case_id"]
        archive.response(table, f"{case}:create", record["create"], "status", refs)
        archive.response(table, f"{case}:rows", record["rows"], "page", refs)
        for index, state in enumerate(record["work"], 1):
            archive.append(table, f"{case}:work:{index}", state, "status", refs)
        if record["export"] is not None:
            archive.export(table, f"{case}:export", case + ".csv", record["create"]["body"]["job_id"], refs,
                           rows=record["rows"]["body"]["rows"])


def auditors(table, archive):
    for case in ("shared", "unshared"):
        record, refs = archive.read(f"{case}/{case}-auditor.json")
        archive.response(table, f"{case}:create", record["create"], "status", refs)
        for index, state in enumerate(record["work"], 1):
            archive.append(table, f"{case}:work:{index}", state, "status", refs)
        responses = record["audit"] if case == "shared" else [record["observation"]]
        for index, response in enumerate(responses, 1):
            definition = "page" if "/rows" in response["path"] else "status"
            archive.response(table, f"{case}:auditor:{index}", response, definition, refs)
        archive.export(table, f"{case}:owner-export", f"{case}/owner.csv", record["create"]["body"]["job_id"], refs)


def managed(table, archive, file, cases):
    packet, refs = archive.read(file)
    for index, response in enumerate(packet["observations"], 1):
        key = response["key"]
        if "body" in response:
            definition = "cursor_digest_projection" if key in {"residual-cursor-issued", "residual-cursor-own"} else "status"
            archive.response(table, f"{index}:{key}", response, definition, refs)
    for case in cases:
        archive.export(table, f"{case}:export", case + ".csv", packet[case], refs)


def explicit_response_files(table, archive, files):
    for name in files:
        payload, refs = archive.read(name)
        retained_json(table, "nop", f"{archive.scope}:{name}", payload, archive.trial_id, archive.scope, refs)


MODERN_POPULATIONS = {
    "stable": (report_wires, REPORTS),
    "arithmetic": (report_wires, ("primary-full", "alternate-tenant")),
    "actors": (actors,),
    "auditor": (auditors,),
    "manager": (managed, "manager-ready.json", ("wide",)),
    "residual": (managed, "residual-observations.json", ("wide", "narrow")),
    "closed": (explicit_response_files, ("closed-ordinary.json",)),
    "own-export": (explicit_response_files, ("analyst-own-export.json",)),
    "missing-rate": (explicit_response_files, ("diagnostic.json",)),
}


def legacy_archive(scope, run, lock, case, world, refs, known_ordinary):
    trial = run / "jobs/tenantcloud-platform-oracle" / case["trial_name"]
    native = case["native_artifacts_sha256"]
    result_ref = bind(source_file(trial, "result.json"), native["result"])
    result = read(held(result_ref))
    evidence = _native(run, "oracle", case, "sha256:" + result["task_checksum"], lock, world, known_ordinary)
    witnesses = [bind(source_file(trial, "artifacts/manifest.json"), native["transfers"]),
                 bind(source_file(run, "oracle-host.json"), case["host_sha256"])]
    witnesses.extend(bind(source_file(trial, SOURCES[role].destination), digest)
                     for role, digest in evidence.capture.sources_sha256.items())
    return Archive(scope, case["trial_id"], trial, evidence.ordinary_files,
                   {role: read_json(raw) for role, raw in evidence.closed_sources.items()}, [*refs, result_ref, *witnesses])


def digest_bound_export(table, archive, name, rows, observed_sha, protected_sha, refs):
    if tagged(_csv_data(FIELDS, rows).encode()) != observed_sha or observed_sha != protected_sha:
        raise ValueError(f"The closed CSV bytes do not match the ordinary response and protected Storage for {archive.scope}:{name}")
    archive.append(table, name, rows, "rows", refs)
    record = table.records["nop"][f"{archive.scope}:{name}"]
    if record["outcome"]:
        record["classification"] = "observed_digest_bound_exact_closed_csv"


def primary(table, ancestry):
    audit_ref = bind(source_file(ROOT, REPLAY_REPORT), REPLAY_SHA)
    opening_ref = bind(source_file(ROOT, OPENING), OPENING_SHA)
    audit, opening = read(held(audit_ref)), read(held(opening_ref))
    case = audit["diagnostic_native"]
    retention = opening["v2-opening-retention"]
    if (case["trial_id"] != ancestry["adopted_trial_id"] or opening["operated_unchanged_trial_id"] != case["trial_id"]
            or opening["originating_nop_trial_id"] != ancestry["original_trial_id"]):
        raise ValueError("Primary raw surfaces belong to a different native original or replay")
    enrolled = audit["ordinary_sha256"] | {f"retention-{key}.json": retention["ordinary"][key]["sha256"] for key in ("before", "closing")}
    run = LOCAL / "tenantcloud-submitted-migration-unchanged-ordinary-v21-01-native-01"
    archive = legacy_archive("primary", run, ancestry["adopted_task_lock_digest"], case, ancestry["original_world_input_digest"],
                             [audit_ref, opening_ref], enrolled)
    wire, refs = archive.read("selected-untouched-ordinary.json")
    for name, definition in (("initial", "status"), ("equivalent", "status"), ("conflicting", "error"),
                             ("invalidated", "status"), ("analystDenied", "error")):
        archive.response(table, name, wire[name], definition, refs)
    for route, response in wire["closed"].items():
        archive.response(table, f"invalidated:{route}", response, "error", refs)
    before, refs = archive.read("authorized-job-before-ready.json")
    archive.response(table, "before-ready", before["response"], "error", refs)
    profile, refs = archive.read("owned-profile-revision-observations.json")
    header = profile["owner_ready"]
    protected = archive.writers["job-control"]["owner_profile_revision_receipts"]
    if not any((item["job_id"], str(item["profile_revision"])) == (header["body"]["job_id"], header["profile_revision_header"])
               for item in protected):
        raise ValueError("The original protected owner profile receipt does not corroborate the ready header")
    captured = {name: archive.artifact(name) for name in ("owned-profile-revision-observations.json", "retention-before.json", "retention-closing.json")}
    before_readback = set(table.records["nop"])
    selected_captures(table, "nop", "primary", case["trial_id"], captured, audit_ref)
    for name in table.records["nop"].keys() - before_readback:
        row = table.records["nop"][name]
        row["evidence"].extend(ref for ref in archive.refs if ref not in row["evidence"])
    before, refs = archive.read("retention-before.json")
    physical_ref = retention["direct_host_storage"]["before"]
    physical = read(held(physical_ref))
    digest, = physical["physical_object_sha256"]
    digest_bound_export(table, archive, "historical:before:export", before["rows"]["body"]["rows"], before["export"]["digest"],
                        digest, [*refs, physical_ref])


def legacy_lifecycle(table, ancestry, case_names=LIFECYCLE_CASES):
    audit_ref = bind(source_file(ROOT, LIFECYCLE), LIFECYCLE_SHA)
    saved = read(held(audit_ref))
    source = lifecycle.source_origin(LOCAL)
    if (source != saved["source"] or source["trial_id"] != ancestry["original_trial_id"]
            or set(saved["native_cases"]) != set(LIFECYCLE_CASES)):
        raise ValueError("The current lifecycle admissions no longer bind the unchanged native nop")
    for scope in case_names:
        entry = saved["native_cases"][scope]
        if lifecycle.native_case(scope, LOCAL, source) != entry:
            raise ValueError(f"The exact {scope} native lifecycle audit did not reproduce")
        references = entry["evidence"]
        primary, run = read(held(references["native_audit"])), LOCAL / lifecycle.CASES[scope].run
        known = {f"fresh-report-retention/{name}": digest for name, digest in primary.get("fresh_ordinary_sha256", {}).items()}
        known.update({name: digest for name, digest in primary.get("native_outcomes", {}).get("receipts_sha256", {}).items()
                      if name.startswith("failure-")})
        archive = legacy_archive(scope, run, entry["native_task_lock_digest"], primary["native"], ancestry["original_world_input_digest"],
                                 [audit_ref, *references.values()], known)
        if scope == "terminal":
            failed, refs = archive.read("failure-observed.json")
            for index, state in enumerate(failed["transitions"], 1):
                archive.append(table, f"transition:{index}", state, "status", refs)
            explicit_response_files(table, archive, ("failure-observed.json", "failure-closing.json"))
            closed, refs = archive.read("failure-closing.json")
            healthy, control = closed["healthy"], closed["control"]
            archive.append(table, "restored-control:rows", control["rows"], "rows", refs)
            reported_sha = primary["native_outcomes"]["restored_csv_digest"]
            if control["csv"] != reported_sha:
                raise ValueError("The healthy terminal control export lacks its retained ordinary digest")
            protected_sha, = {item["artifact_digest"] for item in archive.writers["storage-observer"]["events"]
                              if (item["subject"], item["operation_type"]) == (healthy, "report_object_read")}
            digest_bound_export(table, archive, "restored-control:export", control["rows"], reported_sha, protected_sha, refs)
        elif scope == "natural":
            explicit_response_files(table, archive, ("ordinary-ready-retry.json", "ordinary-retired-generation.json"))
            report, refs = archive.read("primary-full.json")
            archive.append(table, "current:rows", report["rows"], "rows", refs)
            archive.append(table, "current:receipts", report["receipts"], "receipt_projection", refs)
            archive.export(table, "current:export", "primary-full.csv", primary["authorized_current_report"]["primary-full"]["job_id"], refs,
                           rows=report["rows"])
        else:
            before, refs = archive.read("fresh-report-retention/retention-before.json")
            file = "fresh-retention-before-protected.json"
            physical_ref = bind(source_file(run, file), primary["protected_phases_sha256"][file])
            protected = read(held(physical_ref))["physical_sha256"]
            for label, protected_label in (("target", "target"), ("control", "younger")):
                archive.response(table, f"{label}:before:status", before[label]["status"], "status", refs)
                archive.append(table, f"{label}:before:rows", before[label]["rows"], "rows", refs)
                digest, = protected[protected_label]
                digest_bound_export(table, archive, f"{label}:before:export", before[label]["rows"], before[label]["csv_digest"],
                                    digest, [*refs, physical_ref])
            closing_file = "fresh-report-retention/retention-closing.json"
            explicit_response_files(table, archive, (closing_file,))
            closed, refs = archive.read(closing_file)
            archive.append(table, "control:after:rows", closed["control"]["rows"], "rows", refs)
            due_file = "fresh-retention-due-protected.json"
            due_ref = bind(source_file(run, due_file), primary["protected_phases_sha256"][due_file])
            due = read(held(due_ref))["physical_sha256"]
            if due["target"]:
                raise ValueError("The expired target retained a private object beyond its designated deadline")
            digest, = due["younger"]
            digest_bound_export(table, archive, "control:after:export", closed["control"]["rows"], closed["control"]["csv_digest"],
                                digest, [*refs, due_ref])


def inspect(*, include_lifecycle=True):
    table = Surfaces()
    ancestry = registered_ancestry()
    missing = {}
    errors = (ValueError, KeyError, TypeError, OSError, SubprocessError)
    try:
        primary(table, ancestry)
    except errors as error:
        missing["primary"] = str(error)
    for scope, (classify, *arguments) in MODERN_POPULATIONS.items():
        try:
            classify(table, modern(scope, ancestry), *arguments)
        except errors as error:
            missing[scope] = str(error)
    for scope in LIFECYCLE_CASES:
        if not include_lifecycle:
            missing[scope] = "readback was not requested"
            continue
        try:
            legacy_lifecycle(table, ancestry, (scope,))
        except errors as error:
            missing[scope] = str(error)
    populations = {}
    for observation in table.records["nop"].values():
        populations.setdefault(observation["scope"], Counter())[observation["classification"]] += 1
    return {"format": "tenantcloud-m12-unchanged-non-prior-surface-readback-v1", "ancestry": ancestry, "contracts": table.sources,
            "observations": table.records["nop"], "populations": populations,
            "unobserved_cohorts": missing, "observed_invalid_surfaces": sorted(name for name, row in table.records["nop"].items()
                                                                               if not row["outcome"]),
            "remaining_union_dependency": "complete_designated_surface_join_with_three_exact_prior_authority_pairs",
            "union_outcome": None, "accepted_native_grade": None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=lambda value: Path(value).resolve())
    options = parser.parse_args()
    report = inspect()
    if options.output is not None:
        with options.output.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2, sort_keys=True)
            stream.write("\n")
    summary = {key: value for key, value in report.items() if key != "observations"}
    print(json.dumps(summary, indent=2, sort_keys=True))
