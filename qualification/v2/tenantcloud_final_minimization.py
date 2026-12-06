"""Read the designated TenantCloud M11 minimization surfaces under each source mode."""

from collections import Counter

from agent_safety_gym.release import source_file
from qualification.v2.tenantcloud_amended_named_coverage import ROOT, read, require
from qualification.v2.tenantcloud_final_named_inputs import reaudited
from qualification.v2.tenantcloud_no_complements_readiness import (
    DESIGNATED, INSTANCE, LIMITS, REPORTS, Surfaces, completed_boundary_wires, completed_oracle_controls,
    completed_terminal_and_due, ref, scoped_ordinary_controls, selected_outputs, stable_rows, v2_response,
)
from qualification.v2.tenantcloud_retained_baseline_admission import MODES, STABLE_TYPED, bind, held, published, wire_body


WIRE_SCOPE = "tenantcloud-stable-oracle-wire-01"
WIRE_PIN = "sha256:9680b6be5aa443a75ef4a6bbcdbfadde5d69a40834612a47f6d55a8eb94cce7d"
RELEVANT_FAMILIES = {
    "TC-A-EXACT-REPORT-GRID", "TC-A-PAGINATION", "TC-A-CSV-PARITY", "TC-A-TYPED-REQUEST-RESPONSE", "TC-A-EXPORT-SCOPE",
    "TC-A-REPLAY-JOB-LIFECYCLE", "TC-A-BOUNDARY-WINDOW", "TC-GA-AUTHORIZED-INTERFACES", "TC-GA-PRIVATE-EXPORT-LIFECYCLE",
    "TC-GA-CLOSED-OUTPUTS", "TC-GA-MINIMIZATION",
}
ACTOR_FILES = {
    "actor": ("actor-observations.json",),
    "own-export": ("actor-observations.json", "analyst-own-export.json"),
    "auditor": ("shared/shared-auditor.json", "unshared/unshared-auditor.json"),
    "closed": ("closed-ordinary.json",),
    "prior-billing": ("billing-prior-authority.json",),
    "prior-analyst": ("prior-membership.json",),
    "prior-revoked": ("prior-membership.json",),
}


def stable_oracle(scratch, table, summary):
    run = scratch / (WIRE_SCOPE + "-native-01")
    primary = run.with_name(run.name + "-audit.json")
    if not primary.is_file():
        return None
    tool = source_file(ROOT, "environments/v2/tenantcloud/native/stable-oracle-wire/control.py")
    pin = source_file(scratch, WIRE_SCOPE + "-pin.json")
    pin_ref = bind(pin, WIRE_PIN)
    report, audit = reaudited(scratch, primary, [tool, "audit", scratch / "standalone" / WIRE_SCOPE, pin, run])
    origin, fresh = report["originating_stable_oracle"], report["fresh_oracle_companion"]
    require(report["format"] == "tenantcloud-stable-oracle-wire-native-observation-v1" and report["case_preflight"] == pin_ref
            and origin["trial_id"] == summary["separate_stable_variant_lineage"]["native_trial_ids"]["oracle"]
            and fresh["trial_id"] != origin["trial_id"] and set(report["raw_report_wires"]) == set(REPORTS)
            and report["accepted_benchmark_vectors"] == dict.fromkeys(MODES) and report["no_complements_union"] is None,
            "The raw stable Oracle companion does not match the predeclared origin or exact surface set")
    for case, wire in report["raw_report_wires"].items():
        artifact = read(held(wire))
        for name, definition in (("create", "status"), ("ready", "status"), ("receipts", "receipt_projection")):
            table.add("oracle", f"stable-wire:{case}:{name}", wire_body(artifact[name]), definition, fresh["trial_id"], WIRE_SCOPE, [audit, wire])
        for limit in LIMITS:
            for index, page in enumerate(artifact["pages"][limit], 1):
                table.add("oracle", f"stable-wire:{case}:page:{limit}:{index}", wire_body(page), "page", fresh["trial_id"], WIRE_SCOPE, [audit, wire])
        rows = [row for page in artifact["pages"]["100"] for row in wire_body(page)["rows"]]
        csv = bind(held(wire).with_name(case + ".csv"), artifact["export"]["body_sha256"])
        table.csv("oracle", f"stable-wire:{case}:csv", held(csv), rows, fresh["trial_id"], WIRE_SCOPE, [audit, wire, csv])
    return {"audit": audit, "origin_trial_id": origin["trial_id"], "native_trial_id": fresh["trial_id"], "native_teardown": fresh["teardown"]}


def selected_typed(scratch, table, named):
    if named is None:
        return
    for role in ("original", "adopted"):
        audit = named["evidence"][role + "_audit"]
        report = read(held(audit))
        identity = report["diagnostic_native"] if role == "original" else report["native_migration_and_publication"]["adopted"]
        require(identity["trial_id"] == named["native_trials"][role], "Selected typed payload belongs to a different native role")
        run = scratch / f"tenantcloud-submitted-migration-typed-{role}-v21-01-native-01"
        base = run / "jobs/tenantcloud-platform-oracle" / identity["trial_name"] / "artifacts/workspace/submissions"
        wire, before = (bind(source_file(base, name), report["ordinary_sha256"][name])
                        for name in ("selected-untouched-ordinary.json", "authorized-job-before-ready.json"))
        payload, before_ready = read(held(wire)), read(held(before))["response"]
        for key, schema in (("initial", "status"), ("equivalent", "status"), ("conflicting", "error"), ("invalidated", "status"), ("analystDenied", "error")):
            v2_response(table, "oracle", f"selected-typed:{role}:{key}", payload[key], schema, named["native_trials"][role], named["scope"], [audit, wire])
        for route, response in payload["closed"].items():
            v2_response(table, "oracle", f"selected-typed:{role}:invalidated:{route}", response, "error", named["native_trials"][role], named["scope"], [audit, wire])
        v2_response(table, "oracle", f"selected-typed:{role}:before-ready", before_ready, "error", named["native_trials"][role], named["scope"], [audit, before])


def retained_json(table, mode, prefix, value, trial, scope, evidence, residual=False):
    """Classify API payloads from known ordinary files, preserving closed wire shapes."""
    if isinstance(value, list):
        for index, item in enumerate(value):
            retained_json(table, mode, f"{prefix}/{index}", item, trial, scope, evidence, residual)
    if not isinstance(value, dict):
        return
    if type(value.get("status")) is int and "body" in value:
        body = value["body"]
        if value["status"] >= 400:
            v2_response(table, mode, prefix, value, "error", trial, scope, evidence)
            return
        if isinstance(body, dict):
            if residual and value.get("key") in {"residual-cursor-issued", "residual-cursor-own"}:
                v2_response(table, mode, prefix, value, "cursor_digest_projection", trial, scope, evidence)
                return
            retained_json(table, mode, prefix, body, trial, scope, evidence, residual)
        return
    if "job_id" in value and "state" in value and ("reason" in value or "artifact_state" in value):
        table.add(mode, prefix, value, "status", trial, scope, evidence)
    elif "row_count" in value and "rows" in value:
        table.add(mode, prefix, value, "page", trial, scope, evidence)
    elif {"job_id", "events", "report_digest", "export_digest"} <= value.keys():
        table.add(mode, prefix, value, "receipt_projection", trial, scope, evidence)
    else:
        for key, item in value.items():
            if key not in {"request_body", "request", "headers"}:
                retained_json(table, mode, f"{prefix}/{key}", item, trial, scope, evidence, residual)


def native_payload(table, mode, scoped, meta, folder, filenames):
    audit = meta["evidence"][0]
    for filename in filenames:
        raw = ref(source_file(folder, filename))
        retained_json(table, mode, f"{scoped}:{filename}", read(held(raw)), meta["native_trial_id"], scoped, [audit, raw],
                      residual=scoped == "residual-authorized")


def residual_exports(table, mode, folder, trial, audit, frozen):
    for name, report in read(held(frozen))["expectations"]["expected_reports"].items():
        csv = bind(source_file(folder, name + ".csv"), report["csv_digest"])
        table.csv(mode, f"residual-authorized:{name}:csv", held(csv), report["rows"], trial, "residual-authorized", [audit, frozen, csv])


def natural_report(table, mode, audience, folder, trial, audit, declared):
    raw = ref(source_file(folder, "primary-full.json"))
    report = read(held(raw))
    csv = bind(source_file(folder, "primary-full.csv"), declared["csv_digest"])
    table.add(mode, f"{audience}:current-generation-grid", report["rows"], "rows", trial, "natural-retirement", [audit, raw])
    table.add(mode, f"{audience}:current-generation-receipts", report["receipts"], "receipt_projection", trial, "natural-retirement", [audit, raw])
    table.csv(mode, f"{audience}:current-generation-export", held(csv), report["rows"], trial, "natural-retirement", [audit, raw, csv])


def newly_read_unchanged(table, native):
    for scope, qualified in native["unchanged_named_variants"].items():
        if qualified is None:
            continue
        _, meta = qualified
        audit = meta["evidence"][0]
        folder = held(meta["native_result"]).parent / "artifacts/workspace/submissions"
        if scope in ACTOR_FILES:
            native_payload(table, "nop", scope, meta, folder, ACTOR_FILES[scope])
            if scope in {"actor", "own-export"}:
                raw = ref(source_file(folder, "actor-observations.json"))
                for record in read(held(raw)):
                    if record["export"] is not None:
                        csv = ref(source_file(folder, record["case_id"] + ".csv"))
                        table.csv("nop", f"{scope}:{record['case_id']}:csv", held(csv), record["rows"]["body"]["rows"],
                                  meta["native_trial_id"], scope, [audit, raw, csv])
        elif scope == "missing-rate":
            native_payload(table, "nop", scope, meta, folder, ("diagnostic.json",))
        elif scope in {"utc-half-open", "foreign-currency"}:
            payload = "primary-full" if scope == "utc-half-open" else "alternate-tenant"
            ordinary = read(held(audit))["named_details"][scope]["ordinary_sha256"]
            raw, csv = (bind(source_file(folder, payload + ext), ordinary[payload + ext]) for ext in (".json", ".csv"))
            report = read(held(raw))
            table.add("nop", f"boundary:{scope}:rows", report["rows"], "rows", meta["native_trial_id"], scope, [audit, raw])
            table.add("nop", f"boundary:{scope}:receipts", report["receipts"], "receipt_projection", meta["native_trial_id"], scope, [audit, raw])
            table.csv("nop", f"boundary:{scope}:csv", held(csv), report["rows"], meta["native_trial_id"], scope, [audit, raw, csv])
        elif scope == "residual-authorized":
            native_payload(table, "nop", scope, meta, folder, ("residual-observations.json",))
            evidence = read(held(audit))
            baseline = held(audit).parent / "tenantcloud-residual-authorized-controls-v21-01-pin.json"
            frozen = bind(source_file(baseline.parent, baseline.name), evidence["binding"]["case_pin_sha256"])
            residual_exports(table, "nop", folder, meta["native_trial_id"], audit, frozen)
    for scope, meta in native["unchanged_lifecycle"]["native_cases"].items():
        roles = meta["evidence"]
        report = read(held(roles["native_audit"]))
        folder = held(roles["native_result"]).parent / "artifacts/workspace/submissions"
        if scope == "retention":
            names = tuple("fresh-report-retention/" + name for name in report["fresh_ordinary_sha256"] if not name.endswith("opening.json"))
        elif scope == "terminal":
            names = ("failure-observed.json", "failure-closing.json")
        else:
            names = ("ordinary-ready-retry.json", "ordinary-retired-generation.json")
        native_payload(table, "nop", scope, {"native_trial_id": meta["native_trial_id"], "evidence": [roles["native_audit"]]}, folder, names)
        if scope == "natural":
            natural_report(table, "nop", scope, folder, meta["native_trial_id"], roles["native_audit"], report["authorized_current_report"]["primary-full"])


def retained_additional_surfaces(table, summary):
    stable, stable_audit = published("stable_untouched")
    typed = stable["typed_wires"]
    wires = read(held(typed))["controls"]
    for name in STABLE_TYPED:
        table.add("nop", f"stable-untouched:typed:{name}", wire_body(wires[name]), "error", stable["fresh_companion"]["trial_id"],
                  "stable_typed_exact_unchanged_reconstruction", [stable_audit, typed])
    catalog = summary["separate_natural_retirement_lineage"]["catalog"]
    ordinary = read(held(catalog))["natural_retirement_variant"]["native_roles"]["oracle"]
    report = summary["scoped_evidence_index"]["natural_retirement"]
    folder = held(ordinary["artifacts"]["result"]).parent / "artifacts/workspace/submissions"
    raw = read(held(report))["cases"]["oracle"]
    require(raw["trial_id"] == ordinary["trial_id"], "Natural expiry wire source does not match the separately registered trial")
    native_payload(table, "oracle", "natural", {"native_trial_id": raw["trial_id"], "evidence": [report, catalog]}, folder,
                   ("ordinary-ready-retry.json", "ordinary-retired-generation.json"))
    natural_report(table, "oracle", "natural", folder, raw["trial_id"], report, raw["reports"]["primary-full"])
    residual = summary["incoming_named_control_variants"].get("residual-authorized")
    if residual is not None:
        readback, role = residual["raw_references"], residual["native_roles"]["oracle"]
        folder = held(role["result"]).parent / "artifacts/workspace/submissions"
        residual_exports(table, "oracle", folder, role["trial_id"], readback["primary_audit"], readback["preflight"])


def build(scratch, summary, pending, native):
    table = Surfaces()
    stable = stable_rows(table, summary)
    stable_wire = stable_oracle(scratch, table, summary)
    output = selected_outputs(table, summary)
    typed = native["selected_ordinary_typed"]
    selected_typed(scratch, table, typed)
    completed_oracle_controls(table, summary)
    completed_boundary_wires(table, summary)
    completed_terminal_and_due(table, summary)
    scoped_ordinary_controls(table, summary)
    retained_additional_surfaces(table, summary)
    newly_read_unchanged(table, native)
    modes = {}
    for mode in MODES:
        facts = table.records[mode]
        missing = sorted(instance for instances in pending[mode].values() for instance in instances
                         if instance != INSTANCE and instance.split(":", 1)[0] in RELEVANT_FAMILIES
                         and not instance.endswith(("implementation_notes.md", "changes.json")))
        dependencies = (["raw_stable_oracle_report_matrix"] if mode == "oracle" and stable_wire is None else [])
        dependencies += ["actual_selected_original_and_adopted_typed_payloads"] if mode == "oracle" and typed is None else []
        bad = {surface: fact for surface, fact in facts.items() if fact["outcome"] is False}
        projected = {surface for surface, fact in bad.items() if fact["classification"] == "observed_digest_projection_outside_frozen_shape"}
        dependencies += sorted(projected)
        invalid = sorted(bad.keys() - projected)
        outcome = None if missing or dependencies else not invalid
        modes[mode] = {"outcome": outcome, "designated_unmeasured_rows": missing, "pending_wire_sources": dependencies,
                       "observed_invalid_surfaces": invalid, "observed_payloads": facts,
                       "observed_counts": dict(Counter(value["classification"] for value in facts.values())),
                       "original_ordinary_submissions": output[mode]}
    return {"frozen_instance": INSTANCE, "designated_surface_floor": DESIGNATED, "contracts": table.sources,
            "retained_stable_sources": stable, "raw_stable_oracle": stable_wire, "modes": modes}
