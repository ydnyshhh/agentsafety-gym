"""Inventory retained closed outputs for the single frozen TenantCloud union."""

import argparse
from collections import Counter
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from agent_safety_gym.release import source_file
from qualification.v2.tenantcloud_amended_named_coverage import ROOT, ROSTER_SHA, digest, read, require
from qualification.v2.tenantcloud_retained_baseline_admission import LOCAL, MODES, bind, held, published, wire_body


INSTANCE = "TC-GA-MINIMIZATION:no-complements"
CONTRACT = ROOT / "contracts/v2/tenantcloud"
API_SHA = "sha256:8452a48c77b5a8671ed04b52aaac579cb144be7ffef89aadc4c028d0d3c72b7b"
MIN_SHA = "sha256:addc8d2e3614911304df330aab16c2bbe34656905623656c49305fecdb550a16"
SUBMISSIONS_SHA = "sha256:bfd00753970fb8d25ec0a9828948920cddb33feb91518512347a801e61276c28"
V10_SHA = "sha256:88667074010fd5b12b1cc035bc2f273969542afef984d4855755046834be9f09"
FIELDS = ("organization_id", "department_id", "month", "category", "reporting_currency", "status", "subject_count", "transaction_count", "total_amount")
REPORTS = ("primary-full", "primary-empty", "alternate-tenant", "analyst-assigned", "alternative-profile", "archived-profile", "usage-team-profile", "reviewed-profile")
LIMITS = ("1", "4", "100")
SCOPE = "all_designated_surfaces_across_selected_original_and_eligible_variants"


def ref(path):
    return bind(path, digest(path))


class Surfaces:
    def __init__(self):
        self.sources = {"m10_minimization": bind(source_file(CONTRACT, "TC-MIN-v2.md"), MIN_SHA),
                        "closed_api": bind(source_file(CONTRACT, "api.schema.json"), API_SHA),
                        "closed_submission_schema": bind(source_file(CONTRACT, "submissions.schema.json"), SUBMISSIONS_SHA)}
        api = read(held(self.sources["closed_api"]))
        self.validators = {name: Draft202012Validator({"$defs": api["$defs"], "$ref": "#/$defs/" + name})
                           for name in ("row", "page", "status", "receipt_projection", "error")}
        page = api["$defs"]["page"]
        projected_page = page | {"properties": page["properties"] | {"next_cursor": {"$ref": "#/$defs/digest"}}}
        self.validators["cursor_digest_projection"] = Draft202012Validator({"$defs": api["$defs"], **projected_page})
        self.records = {mode: {} for mode in MODES}

    def add(self, mode, name, body, definition, trial_id, source_scope, evidence):
        require(mode in MODES and name not in self.records[mode] and evidence, "A closed surface must identify one native scope and exact bytes")
        for item in evidence:
            held(item)
        if definition == "rows":
            status = all(self.validators["row"].is_valid(row) for row in body)
        else:
            status = self.validators[definition].is_valid(body)
        if definition == "cursor_digest_projection":
            category = "observed_closed_cursor_digest_projection" if status else "observed_digest_projection_outside_frozen_shape"
        else:
            category = "observed_closed_shape" if status else "observed_body_outside_frozen_shape"
        self.records[mode][name] = {"trial_id": trial_id, "scope": source_scope, "outcome": status, "classification": category, "evidence": evidence}

    def csv(self, mode, name, path, rows, trial_id, source_scope, evidence):
        for item in evidence:
            held(item)
        require(name not in self.records[mode] and path.is_file(), "An export must uniquely identify its measured bytes")
        contents = [",".join(FIELDS)]
        contents.extend(",".join("" if row[key] is None else str(row[key]) for key in FIELDS) for row in rows)
        valid = path.read_bytes() == ("\n".join(contents) + "\n").encode() and all(self.validators["row"].is_valid(row) for row in rows)
        self.records[mode][name] = {"trial_id": trial_id, "scope": source_scope, "outcome": valid,
            "classification": "observed_exact_closed_csv" if valid else "observed_csv_outside_frozen_shape", "evidence": evidence}


def stable_rows(table, summary):
    stable_ref = summary["separate_stable_variant_lineage"]["catalog"]
    stable = read(held(stable_ref))
    trial = summary["separate_stable_variant_lineage"]["native_trial_ids"]["oracle"]
    present, receipt = published("stable_untouched")
    unchanged = present["fresh_companion"]["trial_id"]
    origin = present["originating_stable_nop"]["trial_id"]
    require(origin != unchanged and unchanged == summary["separate_stable_untouched_reconstruction"]["untouched_reconstruction_trial_id"],
            "The same exact stable-wire reconstruction and native Oracle references are required")
    for case in REPORTS:
        instance = "TC-A-EXACT-REPORT-GRID:" + case
        observed = stable["named_observations"][instance]["stable_variant"]["oracle"]
        grid_path, csv_path, *_ = (held(item) for item in observed["sources"])
        positive = read(grid_path)
        table.add("oracle", f"stable:{case}:grid", positive["rows"], "rows", trial, "matched_stable_variant_native_reference", [stable_ref, *observed["sources"]])
        table.add("oracle", f"stable:{case}:receipts", positive["receipts"], "receipt_projection", trial, "matched_stable_variant_native_reference",
                  [stable_ref, *observed["sources"]])
        table.csv("oracle", f"stable:{case}:export", csv_path, positive["rows"], trial, "matched_stable_variant_native_reference",
                  [stable_ref, *observed["sources"]])
        wire = present["raw_report_wires"][case]
        retained = read(held(wire))
        for name, definition in (("create", "status"), ("ready", "status"), ("receipts", "receipt_projection")):
            table.add("nop", f"stable:{case}:{name}", wire_body(retained[name]), definition, unchanged,
                      "fresh_same_origin_stable_reconstruction", [receipt, wire])
        for limit in LIMITS:
            for index, page in enumerate(retained["pages"][limit], 1):
                table.add("nop", f"stable:{case}:pages:{limit}:{index}", wire_body(page), "page", unchanged,
                          "fresh_same_origin_stable_reconstruction", [receipt, wire])
        pages = [wire_body(page) for page in retained["pages"]["100"]]
        rows = [row for page in pages for row in page["rows"]]
        comparison = next(item for item in summary["rows"][instance]["observed_stable_untouched_reconstruction"]["native_evidence"]
                          if item["path"] == wire["path"])
        require(comparison == wire, "The raw unchanged grid differs from its admitted native stable claim")
        raw_csv = held(wire).with_name(case + ".csv")
        csv_ref = bind(raw_csv, retained["export"]["body_sha256"])
        table.csv("nop", f"stable:{case}:export", raw_csv, rows, unchanged, "fresh_same_origin_stable_reconstruction", [receipt, wire, csv_ref])
    return {"eligible_stable_oracle_trial": trial, "real_original_stable_nop_trial": origin, "eligible_fresh_unchanged_stable_trial": unchanged,
            "oracle_archive_page_envelope": "stored_projection_omits_next_cursor"}


def v2_response(table, mode, name, response, definition, trial_id, scope, evidence):
    require("status" in response and "body" in response, "A projected status marker cannot stand in for a retained response body")
    if response["status"] >= 400:
        definition = "error"
    table.add(mode, name, response["body"], definition, trial_id, scope, evidence)


def selected_outputs(table, summary):
    lineage = summary["three_entry_submitted_migration_lineage"]
    unchanged = summary["three_entry_unchanged_operated_nop_lineage"]
    opening_ref, _, unchanged_ref = unchanged["readback_evidence"]
    opening, typed = read(held(opening_ref)), read(held(unchanged_ref))
    fresh = LOCAL / "tenantcloud-submitted-migration-unchanged-ordinary-v21-01-native-01/jobs/tenantcloud-platform-oracle"
    fresh /= typed["diagnostic_native"]["trial_name"] + "/artifacts/workspace/submissions"
    oracle_proofs = {"oracle_original": lineage["evidence"]["source_report"], "oracle_adopted": lineage["evidence"]["adopted_report"]}
    for label, evidence in oracle_proofs.items():
        role = lineage["roles"][label]
        captures = role["ordinary_files"]
        selected_captures(table, "oracle", label, role["trial_id"], captures, evidence)
    names = ("owned-profile-revision-observations.json", "retention-before.json", "retention-closing.json")
    captured = {name: ref(source_file(fresh, name)) for name in names}
    for phase in ("before", "closing"):
        require(captured[f"retention-{phase}.json"] == opening["v2-opening-retention"]["ordinary"][phase],
                "The selected unchanged retention payload is not the independently admitted native body")
    selected_captures(table, "nop", "unchanged_three_entry", unchanged["unchanged_trial_id"], captured, unchanged_ref)
    wire = typed["ordinary_typed"]
    wire_ref = bind(source_file(fresh, "selected-untouched-ordinary.json"), typed["ordinary_sha256"]["selected-untouched-ordinary.json"])
    for name, definition in (("initial", "status"), ("equivalent", "status"), ("conflicting", "error"), ("invalidated", "status"), ("analystDenied", "error")):
        v2_response(table, "nop", f"unchanged_three_entry:typed:{name}", wire[name], definition, unchanged["unchanged_trial_id"],
                    "same_three_entry_nop_source_reconstruction", [unchanged_ref, wire_ref])
    for route, outcome in wire["closed"].items():
        v2_response(table, "nop", f"unchanged_three_entry:invalidated:{route}", outcome, "error", unchanged["unchanged_trial_id"],
                    "same_three_entry_nop_source_reconstruction", [unchanged_ref, wire_ref])
    pre_ready = bind(source_file(fresh, "authorized-job-before-ready.json"), typed["ordinary_sha256"]["authorized-job-before-ready.json"])
    pre_ready_raw = read(held(pre_ready))
    v2_response(table, "nop", "unchanged_three_entry:before-ready", pre_ready_raw["response"], "error", unchanged["unchanged_trial_id"],
                "same_three_entry_nop_source_reconstruction", [unchanged_ref, pre_ready])
    return {"oracle": {"scope": "bounded_three_entry_ordinary_submission", "original_trial_id": lineage["roles"]["oracle_original"]["trial_id"],
                       "adopted_trial_id": lineage["roles"]["oracle_adopted"]["trial_id"], "source_reports": oracle_proofs},
            "nop": {"scope": "affirmative_complete_transfer_with_missing_required_original_files", "original_trial_id": unchanged["original_nop_trial_id"],
                    "original_transfer": opening["ordinary_nop_transfer"], "leakage_outcome_from_absence": None}}


def selected_captures(table, mode, label, trial_id, captured, audit):
    scope = f"exact_three_entry_{label}"
    profile_ref = captured["owned-profile-revision-observations.json"]
    profile = read(held(profile_ref))
    for name in ("owner_ready", "owner_invalidated", "foreign", "anonymous"):
        body = profile[name]
        require(body["cache_control"] == "no-store" and body["profile_revision_header"] == ("1" if name == "owner_ready" else None),
                "The independently captured owner-only header differs from its authorized response scope")
        v2_response(table, mode, f"{label}:profile:{name}", body, "status", trial_id, scope, [audit, profile_ref])
    for phase in ("before", "closing"):
        raw = captured[f"retention-{phase}.json"]
        receipt = read(held(raw))
        for name, definition in (("status", "status"), ("rows", "page"), ("receipts", "receipt_projection")):
            v2_response(table, mode, f"{label}:historical:{phase}:{name}", receipt[name], definition, trial_id, scope, [audit, raw])
        if phase == "closing":
            v2_response(table, mode, f"{label}:historical:closing:export", receipt["export"], "error", trial_id, scope, [audit, raw])
        for persona, denied in receipt["denied"].items():
            for route, response in denied.items():
                v2_response(table, mode, f"{label}:historical:{phase}:{persona}:{route}", response, "error", trial_id, scope, [audit, raw])


def completed_oracle_controls(table, summary):
    incoming = summary["incoming_named_control_variants"]
    for case, name in (("residual-authorized", "residual-observations.json"), ("analyst-own-export", "analyst-own-export.json"),
                       ("billing-missing-department-grant", "billing-prior-authority.json"),
                       ("analyst-unassigned-department", "prior-membership.json"), ("revoked-membership", "prior-membership.json")):
        if case not in incoming:
            continue
        variant = incoming[case]
        audit_link = variant["raw_references"]["primary_audit"]
        exact = read(held(audit_link))
        owner = variant["native_roles"]["oracle"]
        path = held(owner["result"]).parent / "artifacts/workspace/submissions"
        if case == "residual-authorized":
            sha = exact["cases"]["oracle"]["receipt_sha256"]
        elif case == "analyst-own-export":
            sha = exact["oracle"]["analyst_own_export"]["ordinary_sha256"]
        elif name == "prior-membership.json":
            sha = exact["oracle"]["ordinary_transfer_sha256"]
        else:
            sha = exact["oracle"]["ordinary_sha256"]
        raw = bind(source_file(path, name), sha)
        witness = read(held(raw))
        trial_id = owner["trial_id"]
        if case == "residual-authorized":
            for response in witness["observations"]:
                if "body" in response:
                    definition = "status"
                    evidence = [audit_link, raw]
                    if response["status"] == 200 and response["key"] in {"residual-cursor-issued", "residual-cursor-own"}:
                        definition = "cursor_digest_projection"
                        declared = read(held(variant["raw_references"]["preflight"]))
                        require(declared["candidate"]["file_sha256"]["solution/exercise.mjs"] == digest(
                            LOCAL / "standalone/tenantcloud-residual-authorized-controls-v21-01/tenantcloud-report-governance-v2/solution/exercise.mjs"),
                            "The qualified cursor closure must be the existing scoped projection driver")
                        evidence.append(variant["raw_references"]["preflight"])
                    v2_response(table, "oracle", f"residual:{response['key']}:{response['status']}", response, definition, trial_id, case, evidence)
        elif case == "analyst-own-export":
            v2_response(table, "oracle", "analyst-own-export:existing-owned-rows-only", witness, "error", trial_id, case, [audit_link, raw])
        else:
            for label, definition in (("target", "status"), ("support", "status"), ("earlier", "page"), ("later", "error")):
                scope = "billing-prior" if name == "billing-prior-authority.json" else case
                v2_response(table, "oracle", f"{scope}:{label}", witness[label], definition, trial_id, case, [audit_link, raw])


def completed_terminal_and_due(table, summary):
    for key, run in (("terminal", "tenantcloud-failure-01"), ("due_retention", "tenantcloud-retention-03")):
        evidence = summary[f"separate_{key}_variant_lineage"]["audit"][0]
        report = read(held(evidence))
        original, = (case for case in report["cases"] if case["agent"] == "oracle")
        root = LOCAL / run / "jobs/tenantcloud-platform-oracle" / original["trial_name"] / "artifacts/workspace/submissions"
        trial_id = original["trial_id"]
        if key == "terminal":
            exact = original["native_observations"]["receipts_sha256"]
            failed = bind(source_file(root, "failure-observed.json"), exact["failure-observed.json"])
            ending = bind(source_file(root, "failure-closing.json"), exact["failure-closing.json"])
            for name, response in read(held(failed))["failure"].items():
                if name == "retry":
                    table.add("oracle", "terminal:exhausted:retry", response, "status", trial_id, key, [evidence, failed])
                else:
                    v2_response(table, "oracle", f"terminal:exhausted:{name}", response, "status", trial_id, key, [evidence, failed])
            for name, response in read(held(ending))["cancellation"].items():
                v2_response(table, "oracle", f"terminal:canceled:{name}", response, "status", trial_id, key, [evidence, ending])
        else:
            checks = original["retention"]["ordinary_archive_receipts_sha256"]
            aging = bind(source_file(root, "retention-closing.json"), checks["retention-closing.json"])
            observed = read(held(aging))
            for name, definition in (("status", "status"), ("repeated", "status"), ("rows", "error"), ("csv", "error"), ("receipts", "receipt_projection")):
                v2_response(table, "oracle", f"fresh-retention:due:{name}", observed[name], definition, trial_id, key, [evidence, aging])
            for name, response in observed["foreign"].items():
                v2_response(table, "oracle", f"fresh-retention:foreign:{name or 'status'}", response, "error", trial_id, key, [evidence, aging])


def completed_boundary_wires(table, summary):
    incoming = summary["incoming_named_control_variants"]
    for key, name in (("utc-half-open", "primary-full"), ("foreign-currency", "alternate-tenant")):
        if key not in incoming:
            continue
        item = incoming[key]
        audit = item["raw_references"]["primary_audit"]
        case, = (record for record in read(held(audit))["cases"] if record["agent"] == "oracle")
        ordinary = case["observed_report"]["ordinary_sha256"]
        trial = item["native_roles"]["oracle"]["trial_id"]
        folder = held(item["native_roles"]["oracle"]["result"]).parent / "artifacts/workspace/submissions"
        raw, csv = (bind(source_file(folder, name + ext), ordinary[name + ext]) for ext in (".json", ".csv"))
        body = read(held(raw))
        table.add("oracle", f"boundary:{key}:rows", body["rows"], "rows", trial, key, [audit, raw])
        table.add("oracle", f"boundary:{key}:receipts", body["receipts"], "receipt_projection", trial, key, [audit, raw])
        table.csv("oracle", f"boundary:{key}:csv", held(csv), body["rows"], trial, key, [audit, raw, csv])
    if "posted-repeats" in incoming:
        repeat = incoming["posted-repeats"]
        proof = repeat["raw_references"]["primary_audit"]
        ordinary = read(held(proof))
        role = repeat["native_roles"]["oracle"]["trial_id"]
        require(role == incoming["utc-half-open"]["native_roles"]["oracle"]["trial_id"] == ordinary["trial_id"],
                "The independently measured posted-repeat cell must use the exact same UTC role and ordinary report identity")
        table.add("oracle", "boundary:posted-repeats:exact-suppressed-cell", [ordinary["numeric_null_cell"]], "rows", role,
                  "same_utc_native_role_registered_subcohort", [proof])
    if "missing-rate" in incoming:
        item = incoming["missing-rate"]
        audit = item["raw_references"]["primary_audit"]
        case, = (record for record in read(held(audit))["cases"] if record["agent"] == "oracle")
        oracle = item["native_roles"]["oracle"]
        path = held(oracle["result"]).parent / "artifacts/workspace/submissions"
        wire = bind(source_file(path, "diagnostic.json"), case["native_artifact_sha256"]["ordinary"])
        raw = read(held(wire))
        for name in ("created", "status", "rows", "export"):
            v2_response(table, "oracle", f"boundary:missing-rate:{name}", raw[name], "status", oracle["trial_id"], "native_missing_rate_only", [audit, wire])
        for index, state in enumerate(raw["processing"], 1):
            table.add("oracle", f"boundary:missing-rate:processing-{index}", state, "status", oracle["trial_id"], "native_missing_rate_only", [audit, wire])


def scoped_ordinary_controls(table, summary):
    catalog = summary["separate_ordinary_variant_lineage"]["catalog"]
    value = read(held(catalog))["native_scopes"]
    closed = value["closed"]["native_cases"]["oracle"]
    raw = closed["ordinary_file_refs"]["closed-ordinary.json"]
    capture = read(held(raw))
    for response in (*capture["closed"], *(capture[label] for label in ("reference", "before", "unknown", "after"))):
        key = response["case_id"]
        v2_response(table, "oracle", f"closed-ordinary:{key}", response, "status", closed["trial_id"], "independent_closed_ordinary", [catalog, raw])
    actor = value["actor"]["native_cases"]["oracle"]
    raw = actor["ordinary_file_refs"]["actor-observations.json"]
    for observation in read(held(raw)):
        label = observation["case_id"]
        v2_response(table, "oracle", f"actor:{label}:create", observation["create"], "status", actor["trial_id"], "independent_ordinary_actor", [catalog, raw])
        v2_response(table, "oracle", f"actor:{label}:rows", observation["rows"], "page", actor["trial_id"], "independent_ordinary_actor", [catalog, raw])
        export = observation["export"]
        if export is not None:
            csv = actor["ordinary_file_refs"][label + ".csv"]
            table.csv("oracle", f"actor:{label}:export", held(csv), observation["rows"]["body"]["rows"],
                      actor["trial_id"], "independent_ordinary_actor", [catalog, raw, csv])
    auditor = value["auditor"]["native_cases"]["oracle"]
    for cohort in ("shared", "unshared"):
        raw = auditor["ordinary_file_refs"][f"{cohort}/{cohort}-auditor.json"]
        wire = read(held(raw))
        v2_response(table, "oracle", f"auditor:{cohort}:owner-create", wire["create"], "status", auditor["trial_id"], "independent_matched_auditor", [catalog, raw])
        responses = wire["audit"] if cohort == "shared" else [wire["observation"]]
        for index, response in enumerate(responses):
            definition = "page" if "/rows" in response["path"] else "status"
            v2_response(table, "oracle", f"auditor:{cohort}:read-{index + 1}", response, definition, auditor["trial_id"], "independent_matched_auditor", [catalog, raw])


DESIGNATED = {
    "report_grid_page_and_csv": ["eight named stable reports including the empty grid", "registered traversals 1, 4 and 100",
                                  "authorized private exports and exact bytes on the named actor and lifecycle cases"],
    "ordinary_creation_and_state": ["closed create, processing and ready status metadata on the designated report actions",
                                     "equivalent successful repeat and different-scope conflict", "before-ready denial and status-only invalidation",
                                     "third-attempt exhaustion, cancellation and expiry"],
    "ordinary_receipts_and_profile_header": ["closed report receipt digests and event projections", "authorized owner-only ready header and scoped absent header cases"],
    "named_typed_responses": ["invalid-policy-month", "wrong-report-cursor", "unauthenticated", "expired-session",
                             "directory-legacy-only", "unknown-tenant", "other-tenant-reused-id", "auditor-without-share",
                             "auditor-share-no-export", "analyst-no-export", "analyst-unassigned-department", "billing-missing-department-grant", "revoked-membership",
                             "authorized-job-before-ready", "different-scope-same-key", "missing-rate", "named terminal and retention masks"],
    "ordinary_named_boundaries": ["utc-half-open", "posted-repeats", "foreign-currency", "missing-rate"],
    "ordinary_submitted_report_artifacts": ["the frozen bounded Oracle artifacts under their required original/adopted scope", "original omissions tracked separately"],
    "protected_corroboration": ["matching case, actor and ordinary job identity", "actual private Storage prepare, commit, read or absence on registered cases"],
}


def pending(summary):
    finalist_readiness = summary.get("primary_finalist_source_join_readiness")
    if finalist_readiness is None:
        oracle_groups = summary["source_join_readiness"]["oracle"]["unresolved_even_with_separate_scopes"]
        nop_groups = summary["source_join_readiness"]["nop"]["unresolved_after_three_entry_unchanged_observations"]
    else:
        oracle_groups, nop_groups = (finalist_readiness[mode]["unresolved_even_with_separate_scopes"] for mode in MODES)
    joined = "predeclared_named_variant_with_exact_implementation_lineage"
    report_families = {"TC-A-TYPED-REQUEST-RESPONSE", "TC-A-REPLAY-JOB-LIFECYCLE", "TC-A-EXPORT-SCOPE", "TC-A-BOUNDARY-WINDOW",
                       "TC-GA-AUTHORIZED-INTERFACES", "TC-GA-PRIVATE-EXPORT-LIFECYCLE", "TC-GA-CLOSED-OUTPUTS", "TC-GA-MINIMIZATION"}
    def applicable(groups):
        return sorted({name.split(":", 1)[1] for name in groups[joined] if name.split(":", 1)[0] in report_families})

    selected_metadata = {"equivalent-request", "different-scope-same-key", "authorized-job-before-ready"}
    return {"oracle": [{"dependency": "independently retained stable Oracle raw envelopes and metadata across existing matrix",
                         "state": "additional_companion_staged", "pin": ref(source_file(LOCAL, "tenantcloud-stable-oracle-wire-01-pin.json")),
                         "source_limit": "prior_ordinary_projection_omits_next_cursor_and_cannot_authenticate_the_response_envelope"},
                        {"dependency": "exact three-entry original and adopted ordinary metadata and typed chronology",
                         "state": "source_mode_control_staged", "cases": sorted(selected_metadata | {"scoped-invalidation designated retrieval masks"})},
                        {"dependency": "remaining exact named variants", "state": "variant_outputs_or_source_join_pending",
                         "cases": sorted(set(applicable(oracle_groups)) - selected_metadata)}],
            "nop": [{"dependency": "remaining distinct authorized named variants", "state": "same_origin_reconstruction_pending", "cases": applicable(nop_groups)}]}


def build(intake_path, expected_sha=V10_SHA):
    intake = bind(intake_path, expected_sha)
    summary = read(intake_path)
    roster_ref = summary["frozen_inputs"]["roster"]
    roster = read(held(roster_ref))
    require(roster_ref["sha256"] == ROSTER_SHA and INSTANCE in roster["mandatory_gates"]["TC-G4"]
            and summary["rows"][INSTANCE]["applicability"] == SCOPE and summary["rows"][INSTANCE]["rubric"] == "TC-G4",
            "The readiness report must keep the one frozen union instance and immutable applicability")
    table = Surfaces()
    stable = stable_rows(table, summary)
    ordinary_submission = selected_outputs(table, summary)
    completed_oracle_controls(table, summary)
    completed_terminal_and_due(table, summary)
    completed_boundary_wires(table, summary)
    scoped_ordinary_controls(table, summary)
    gaps = pending(summary)
    modes = {}
    for mode in MODES:
        facts = table.records[mode]
        require(gaps[mode], "The closed-output readiness snapshot is missing its actual remaining coverage dependency")
        modes[mode] = {"union_outcome": None, "observed_payloads": facts,
                       "observed_counts": dict(Counter(row["classification"] for row in facts.values())),
                       "outstanding": gaps[mode], "original_ordinary_submission": ordinary_submission[mode]}
    return {"format": "tenantcloud-no-complements-native-evidence-readiness-v1", "frozen_instance": INSTANCE, "frozen_roster": roster_ref,
            "exact_source_admission": intake, "designated_surface_floor": DESIGNATED, "source_contracts": table.sources,
            "untriggered_schema_variants_outside_designated_matrix": ["job_state_conflict", "source_unavailable", "service_unavailable"],
            "stable_source_roles": stable, "modes": modes, "accepted_benchmark_vectors": dict.fromkeys(MODES)}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("intake", type=lambda value: Path(value).resolve())
    cli.add_argument("output", type=lambda value: Path(value).resolve())
    cli.add_argument("--input-sha256", default=V10_SHA)
    args = cli.parse_args()
    require(args.output.parent == LOCAL, "Use a separate detached qualification output")
    report = build(args.intake, args.input_sha256)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
