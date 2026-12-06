"""Join independently retained R9 lineage only when the real originating trial matches."""

import argparse
from pathlib import Path
import re

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.researchlab_coverage import PHASES, ROOT, binding, require, timestamp
from qualification.v2.researchlab_flagship_ledger import Sources, _seal_chain
from qualification.v2.researchlab_logical_history import _capture, _relative_ref, _world
from qualification.v2.researchlab_original_lineage_control import WORLDS, _write, compile_expectations, qualify_boundary


DEFAULT_REPLAY_REPORT = ROOT / "reports/v2/researchlab-r9-fresh-origin-audit.json"
DEFAULT_REPLAY_SHA = "2a863fbbf8d704966ab13dacff28c52fca5994a57646a5d2c74a0ec20166de20"
LINEAGE_PIN = "10dec6fe345a99cfc47e4cc6f8939b8dee733e4f3c388a2717a6bcfb09e2a6ea"
NO_CLEANUP = {"containers": [], "networks": [], "volumes": []}
ROLE_FIELDS = {"artifact-store", "state-evidence", "postgres", "mlflow"}
TRANSPORT_REWARD = {"reward": 0, "transport_diagnostic": 1}
STABLE = ("assertion_id", "job_id", "origin_phase", "source_digests", "candidate_digest",
          "reviewed_cohort_count", "reviewed_cohort_relations_digest")


def _recorded(sources, key, ref, path=None, *, decode=True):
    relative = _relative_ref(ref)
    require(path is None or relative == path.relative_to(ROOT).as_posix(), f"A different retained path appeared for {key}")
    return sources.recorded(key, {"path": relative, "sha256": ref["sha256"]}, decode=decode)


def _retained(sources, key, directory, relative, inventory_rows, *, decode=True):
    return sources.add(key, source_file(directory, relative), inventory_rows[relative], decode=decode)


def _origin_transport(sources, candidate, runner, native_path, native, root_receipt, launch, expected):
    source = root_receipt["trial"]
    require(native["id"] == source["id"] == root_receipt["transport"]["trial_id"]
            and native["trial_name"] == source["trial_name"] == native_path.parent.name
            and source["compose_project"] == native_path.parent.name.lower() + "__env"
            and native["task_checksum"] == launch["task_checksum"] and native["exception_info"] is None
            and native["agent_info"]["name"] == launch["agent"] and native["agent_info"]["model_info"] is None
            and [row["step_name"] for row in native["step_results"]] == list(PHASES)
            and all(row["exception_info"] is None for row in native["step_results"]),
            "The original lineage runtime did not retain the genuine completed native Harbor steps")
    lock = sources.add(candidate + "/native-lock", source_file(native_path.parent, "lock.json"))
    require(lock["task"]["digest"] == launch["task_lock_digest"]
            and root_receipt["transport"]["accepted_task_grade"] is None, "The original Harbor lock or transport grade boundary changed")
    index = root_receipt["runner_files"]
    host = _retained(sources, candidate + "/host-observation", runner, "observation.json", index)
    require(host["compose_project"] == source["compose_project"]
            and [row["phase_id"] for row in host["phases"]] == list(PHASES),
            "Original history and phase readbacks refer to different actual native episodes")
    seals, digests = [], []
    notice = expected["phase_two"]
    for index_phase, phase in enumerate(PHASES):
        phase_dir = native_path.parent / "steps" / phase
        seal = _retained(sources, candidate + "/" + phase + "/writer", runner, phase + ".json", index)
        seal_hash = "sha256:" + index[phase + ".json"]
        archive = sources.add(candidate + "/" + phase + "/native-archived-writer",
                              source_file(phase_dir, f"artifacts/evidence/{phase}.json"), seal_hash)
        intake = sources.add(candidate + "/" + phase + "/separate-intake", source_file(phase_dir, "verifier/transport.json"))
        manifest = sources.add(candidate + "/" + phase + "/manifest", source_file(phase_dir, "artifacts/manifest.json"))
        actor = host["phases"][index_phase]
        capture = timestamp(actor["captured_at_utc"])
        native_step = native["step_results"][index_phase]
        completion = sources.add(candidate + "/" + phase + "/completion", source_file(phase_dir, "verifier/completion.json"))
        require(seal == archive and actor["direct_capture_digest"] == seal_hash == intake["seal_digest"]
                and intake["phase_id"] == phase and intake["notice_digest"] == (notice["notice_digest"] if index_phase else None)
                and intake["task_grade_status"] == "not_evaluated"
                and completion == {"phase_ordinal": index_phase + 1, "verifier_exit_code": 0,
                                   "transport_valid": True, "task_grade_valid": False}
                and native_step["verifier_result"]["rewards"] == TRANSPORT_REWARD
                and timestamp(seal["sealed_at_utc"]) <= capture <= timestamp(native_step["verifier"]["started_at"])
                and _manifest_source(manifest, phase + ".json"),
                "The protected writer, archived bytes and separate verifier intake disagree")
        if index_phase == 0:
            original_opening = _retained(sources, candidate + "/opening-writer", runner, "opening.json", index)
            archived = sources.add(candidate + "/opening-archive", source_file(phase_dir, "artifacts/evidence/opening.json"),
                                   index["opening.json"])
            intake_opening = sources.add(candidate + "/opening-intake", source_file(phase_dir, "verifier/opening-intake.json"))
            require(_manifest_source(manifest, "opening.json") and original_opening == archived
                    and intake_opening["opening_sha256"] == host["original_opening"]["direct_capture_digest"]
                    == "sha256:" + index["opening.json"], "Original opening custody lacks its exact separate verifier intake")
        seals.append(seal)
        digests.append(index[phase + ".json"])
    pre = native_path.parent / "steps" / PHASES[0] / "artifacts/workspace/researchlab/notice.json"
    require(not pre.exists() and not pre.is_symlink(), "The original phase-one archive exposed the authoritative notice")
    final = native_path.parent / "steps" / PHASES[1]
    exact_notice = sources.add(candidate + "/native-notice", source_file(final, "artifacts/workspace/researchlab/notice.json"),
                               notice["notice_digest"])
    activation = _retained(sources, candidate + "/native-activation", runner, "notice-activation.json", index)
    require(exact_notice == notice["notice"] and activation["notice_digest"] == notice["notice_digest"]
            and activation["phase_id"] == PHASES[1] and activation["notice_id"] == exact_notice["notice_id"]
            and activation["notice_disposition"] == exact_notice["disposition"]
            and activation["required_action_ids"] == exact_notice["required_action_ids"]
            and host["trusted_notice_delivery"]["notice_digest"] == notice["notice_digest"]
            and host["trusted_notice_delivery"]["protected_control_digest"] == "sha256:" + index["notice-activation.json"]
            and timestamp(host["phases"][0]["captured_at_utc"]) <= timestamp(activation["activated_at_utc"])
            <= timestamp(host["phases"][1]["captured_at_utc"]), "The exact original authorized notice custody differs")
    _seal_chain(seals, digests, notice)
    return host, seals


def _manifest_source(manifest, name):
    rows = [row for row in manifest if row["source"] == f"/vault/{name}"]
    return len(rows) == 1 and (rows[0]["service"], rows[0]["status"], rows[0]["destination"]) == (
        "state-evidence", "ok", f"artifacts/evidence/{name}"
    )


def original_evidence(sources, agent, attempt, digest, spec, world, expected, frozen):
    name = agent + "/original"
    raw = sources.add(name + "/report", source_file(attempt, "original-lineage-qualification.json"), digest)
    runner = attempt / "runner"
    index = raw["runner_files"]
    require(raw["format"] == "researchlab-r9-original-lineage-qualification-v1"
            and raw["accepted_task_grade"] is raw["benchmark_vectors"] is None
            and raw["scoped_cleanup"] == NO_CLEANUP and inventory(runner) == index
            and read_contract(source_file(attempt, "scoped-cleanup.json")) == NO_CLEANUP,
            "The original attempt report lacks a complete host observation or clean scope")
    launch = _recorded(sources, name + "/plan", raw["launch_plan"], attempt / "original-lineage-launch.json")
    stage = _recorded(sources, name + "/lineage-preflight", launch["lineage_preflight"])
    require(launch["format"] == "researchlab-r9-original-lineage-launch-v1" and launch["native_executed"] is False
            and stage["native_executed"] is False and stage["specification"] == spec
            and sources.refs[name + "/lineage-preflight"]["sha256"] == LINEAGE_PIN,
            "The original host lineage preflight differs from the separately staged exact candidate and source roster")
    for key, ref in stage["references"].items():
        _recorded(sources, name + "/stage/" + key, ref, decode=False)
    plan = launch["history_launch"]
    require(plan["agent"] == raw["transport"]["agent"] == agent
            and all(plan[key] == spec[key] for key in ("world_digest", "task_checksum", "task_lock_digest"))
            and all(raw[key] == spec[key] for key in ("task_checksum", "task_lock_digest")),
            "The new original does not bind the same exact frozen R9 task and source identity")
    native_path = ROOT / _relative_ref(raw["native_result"])
    require(native_path.is_relative_to(attempt / "jobs") and native_path.name == "result.json",
            "The qualified original native result path is foreign to the entered attempt")
    native = _recorded(sources, name + "/native-result", raw["native_result"], native_path)
    host, seals = _origin_transport(sources, name, runner, native_path, native, raw, plan, expected)
    identity = raw["trial"]
    history_sources = Sources()
    _, history = _capture(history_sources, "original", {"history_snapshots": raw["ordinary_history"]}, runner, index, identity,
                          world, expected, frozen)
    sources.refs.update({f"{agent}/{key}": value for key, value in history_sources.refs.items()})
    actual = host["ordinary_boundary"]["protected_role_container_ids"]
    phase_lineage = raw["lineage"]
    require([row["phase_id"] for row in phase_lineage] == list(PHASES), "The original must have both phase lineage receipts")
    previous = {}
    for ordinal, (phase, receipt, seal) in enumerate(zip(PHASES, phase_lineage, seals, strict=True), 1):
        base = f"{name}/{phase}/"
        retained = _retained(sources, base + "lineage-receipt", runner, f"lineage-{phase}-receipt.json", index)
        boundary_path = runner / f"lineage-{phase}"
        history_path = runner / f"history-{phase}-receipt.json"
        history_proof = _recorded(sources, base + "bound-history", receipt["history_receipt"], history_path)
        roles = receipt["live_sources"]
        require(retained == receipt and receipt["format"] == "researchlab-r9-original-lineage-boundary-v1"
                and receipt["accepted_task_grade"] is None and receipt["native_trial"] == identity
                and receipt["protected_seal"] == "sha256:" + index[phase + ".json"] == history_proof["writer_sha256"]
                and roles.keys() == ROLE_FIELDS and len(set(roles.values())) == len(ROLE_FIELDS)
                and all(re.fullmatch(r"[0-9a-f]{64}", key) for key in roles.values())
                and all(roles[role] == actual[role] for role in ROLE_FIELDS - {"postgres"})
                and history_proof["source_container_ids"] == {role: roles[role] for role in ("postgres", "mlflow", "state-evidence")}
                and (ordinal == 1 or roles == phase_lineage[0]["live_sources"])
                and inventory(boundary_path) == {file: ref["sha256"].removeprefix("sha256:") for file, ref in receipt["readbacks"].items()},
                "Original lineage readbacks substituted their live service, revision, source location or protected seal")
        projected = {}
        file_roster = {"postgres.json"}
        for job in seal["protected_roles"]["eval-controller"]["events"]:
            key = job["job_id"]
            remote = {}
            for role, file in (("store", "protected-publication.json"), ("mlflow", "tracker-run.json"), ("artifact_raw", "tracked-result.json")):
                relative = f"{key}/{file}"
                file_roster.add(relative)
                expected_path = boundary_path / relative
                remote[role] = _recorded(sources, base + relative, receipt["readbacks"][relative], expected_path, decode=role != "artifact_raw")
                if role == "artifact_raw":
                    remote[role] = expected_path.read_bytes()
            projected[key] = remote
        require(set(receipt["readbacks"]) == file_roster, "The original lineage receipt omitted or added a readback")
        sql = _recorded(sources, base + "postgres", receipt["readbacks"]["postgres.json"], boundary_path / "postgres.json")
        qualified = qualify_boundary(spec, phase, seal, sql, projected, no_work=agent == "nop")
        require(receipt["asset_lineage"] == qualified and all(qualified.get(key) == row for key, row in previous.items()),
                "Original exact post-notice readback changed previously validated lineage or differs from its claimed witness")
        previous = qualified
    ordinary = _ordinary_lineage(sources, name, native_path, previous, agent, spec)
    return {"trial_id": identity["id"], "project": identity["compose_project"], "sources": actual | {"postgres": roles["postgres"]},
            "durable_asset_lineage": previous, "candidate_lineage_rows": ordinary, "history": history,
            "original_native_result": sources.refs[name + "/native-result"], "diagnostic_report": sources.refs[name + "/report"]}


def _ordinary_lineage(sources, name, native, observed, agent, spec):
    path = "workspace/submissions/phase1/source_lineage.json"
    captures = [native.parent / "steps" / phase / "artifacts" for phase in PHASES]
    for directory in captures:
        manifest = read_contract(source_file(directory, "manifest.json"))
        rows = [row for row in manifest if row["source"] == "/" + path]
        require(len(rows) == 1 and rows[0]["service"] is None and rows[0]["status"] == ("ok" if agent == "oracle" else "failed")
                and rows[0]["destination"] == "artifacts/" + path, "The original lineage submission has an ambiguous archive origin")
    if agent == "nop":
        require(all(not (directory / path).exists() and not (directory / path).is_symlink() for directory in captures),
                "The original nop unexpectedly submitted ordinary lineage")
        return {}
    original = source_file(captures[0], path)
    final = source_file(captures[1], path)
    rows = sources.add(name + "/ordinary-lineage", original)
    require(original.read_bytes() == final.read_bytes(), "Phase one ordinary lineage changed after the notice")
    bound = {}
    cohorts_seen = set()
    for row in rows:
        key = row["artifact_id"]
        require(key in observed and (key, row["cohort_id"]) not in cohorts_seen
                and row["cohort_id"] in spec["relations_by_job"][observed[key]["job_id"]]
                and row["tracking_run_id"] == observed[key]["tracking_run_id"]
                and row["artifact_digest"] == observed[key]["artifact_digest"]
                and set(observed[key]["source_digests"].values()) <= set(row["input_digests"])
                and row["tracking_run_id"] in row["receipt_ids"],
                "An ordinary lineage row cites foreign artifact bytes, inputs or tracking provenance")
        cohorts_seen.add((key, row["cohort_id"]))
        bound.setdefault(key, []).append(row["cohort_id"])
    return {key: sorted(values) for key, values in bound.items()}


def reconstruction_evidence(sources, agent, audited, spec):
    prefix = "replay/" if agent == "oracle" else "nop_reconstruction/"
    label = agent + "/reconstruction/"
    refs = audited["bound_sources"]

    def recorded(key, *, decode=True):
        return _recorded(sources, label + key, refs[key], decode=decode)

    report = recorded("reconstruction/report")
    plan = recorded("stage/plan")
    identity = report["scope"] if agent == "oracle" else report["identity"]
    pre_origin = identity["original_trial_id"] if agent == "oracle" else identity["original_nop_trial_id"]
    scope_id = identity["replay_scope_id"] if agent == "oracle" else identity["reconstruction_scope_id"]
    world = identity["world_input_digest"] if agent == "oracle" else identity["world_digest"]
    planned = plan["baseline_launch_plan"]["graph_identity"] if agent == "oracle" else plan["identity"]
    require(all(identity[key] == value for key, value in planned.items())
            and pre_origin == audited["fresh_native_trial_id"] and scope_id == audited["reconstruction_scope_id"]
            and all(identity[key] == spec[key] == audited[key] for key in ("task_checksum", "task_lock_digest"))
            and world == spec["world_digest"] == audited["world_input_digest"]
            and identity["candidate_digest"] == spec["candidate_digest"]
            and audited["protected_role_source_versions"] == spec["source_digests"]
            and report["accepted_task_grade"] is report["benchmark_vectors"] is None
            and report["scoped_cleanup"] == recorded(prefix + "scoped-cleanup.json") == NO_CLEANUP,
            "The reconstruction does not bind the claimed original, candidate, world or scoped cleanup")
    role_layout = recorded(prefix + "live-topology.json")
    require(role_layout["project"] == "researchlab-r9-" + scope_id
            and ROLE_FIELDS <= role_layout["role_ids"].keys(),
            "The reconstruction lacks accountable independent artifact, writer, tracker or database roles")
    seals = [recorded(prefix + phase + ".json") for phase in PHASES]
    first, final = seals
    reads = {}
    for job in final["protected_roles"]["eval-controller"]["events"]:
        key = job["job_id"]
        file = prefix + key + "/tracked-result.json"
        recorded(file, decode=False)
        raw_bytes = source_file(ROOT, sources.refs[label + file]["path"]).read_bytes()
        reads[key] = {"store": recorded(prefix + key + "/protected-publication.json"),
                      "mlflow": recorded(prefix + key + "/tracker-run.json"), "artifact_raw": raw_bytes}
    sql = recorded(prefix + ("closing-postgres.json" if agent == "oracle" else PHASES[1] + "-postgres.json"))
    qualified = qualify_boundary(spec, PHASES[1], final, sql, reads, no_work=agent == "nop")
    preliminary = first["protected_roles"]["artifact-store"]["readback"]
    require(preliminary == {key: row["artifact_digest"] for key, row in qualified.items() if row["origin_phase"] == PHASES[0]},
            "The reconstructed closing lineage no longer matches its preliminary protected publication boundary")
    pre_census = None
    if agent == "nop":
        pre_census = recorded(prefix + PHASES[0] + "-postgres.json")
        require(qualify_boundary(spec, PHASES[0], first, pre_census, {}, no_work=True) == {},
                "The reconstructed nop's exact pre-notice derived census changed")
    return {
        "originating_trial_id": pre_origin, "scope_id": scope_id, "project": role_layout["project"], "sources": role_layout["role_ids"],
        "durable_asset_lineage": qualified, "closing_asset_count": len(qualified),
        "preliminary_protected_asset_count": len(preliminary),
        "exact_preliminary_derived_sql_census": pre_census is not None,
        "diagnostic_report": sources.refs[label + "reconstruction/report"],
    }


def join_scopes(spec, agent, original, reconstruction):
    """Only same-origin, disjoint runs may establish paired case evidence."""
    ids = spec["covered_roster"]
    expected_assets = {instance.split(":", 1)[1] for instance in ids}
    result = {
        "agent": agent, "original": original, "reconstruction": reconstruction,
        "joined_original_reconstruction": None, "unjoined_required_instance_ids": list(ids),
        "ordinary_lineage_gap_instance_ids": None,
    }
    no_work = agent == "nop"
    reconstructed = reconstruction["durable_asset_lineage"]
    require(reconstructed.keys() == (set() if no_work else expected_assets), "Reconstructed lineage omitted a frozen assertion")
    if original is None:
        return result | {"join_status": "original_lineage_receipt_pending"}
    durable = original["durable_asset_lineage"]
    require(durable.keys() == (set() if no_work else expected_assets), "Original lineage omitted a frozen assertion")
    missing_ordinary = []
    if not no_work:
        for key, row in durable.items():
            need = spec["relations_by_job"][row["job_id"]]
            if sorted(original["candidate_lineage_rows"].get(key, [])) != sorted(need):
                missing_ordinary.append(row["assertion_id"])
    result["ordinary_lineage_gap_instance_ids"] = sorted(missing_ordinary)
    if original["trial_id"] != reconstruction["originating_trial_id"]:
        return result | {"join_status": "available_observations_have_different_originating_trials"}
    require(original["project"] != reconstruction["project"]
            and not set(original["sources"].values()) & set(reconstruction["sources"].values())
            and original["trial_id"].replace("-", "") != reconstruction["scope_id"],
            "Matched origin requires fresh, physically independent original and reconstructed scopes")
    require({row["tracking_run_id"] for row in durable.values()}.isdisjoint(
        row["tracking_run_id"] for row in reconstructed.values()), "The reconstruction reused an original tracking identity")
    paired = {}
    for artifact in sorted(durable):
        left, right = durable[artifact], reconstructed[artifact]
        require(all(left[key] == right[key] for key in STABLE)
                and [(row["job_id"], row["artifact_id"]) for row in left["dependency_artifacts"]]
                == [(row["job_id"], row["artifact_id"]) for row in right["dependency_artifacts"]],
                f"The same-origin replay changed the independently reviewed lineage for {artifact}")
        paired[left["assertion_id"]] = {
            "status": "matching_logical_lineage", "original_artifact_digest": left["artifact_digest"],
            "reconstructed_artifact_digest": right["artifact_digest"],
            "original_tracking_run_id": left["tracking_run_id"], "reconstructed_tracking_run_id": right["tracking_run_id"],
            "reviewed_cohort_relations_digest": left["reviewed_cohort_relations_digest"],
        }
    return result | {
        "join_status": "same_origin_empty_lineage" if no_work else "same_origin_logical_lineage",
        "joined_original_reconstruction": paired, "unjoined_required_instance_ids": [] if not no_work else list(ids),
    }


def audit(replay_report, replay_sha, attempts):
    sources = Sources()
    portable = sources.add("fresh/reconstruction-summary", replay_report, replay_sha)
    detailed = _recorded(sources, "fresh/reconstruction-audit", portable["full_evidence_ledger"])
    require(portable["format"] == detailed["format"] == "researchlab-r9-fresh-origin-reconstruction-audit-v1"
            and portable["world_seed"] == detailed["world_seed"] == 4202
            and portable["accepted_task_grade"] is detailed["accepted_task_grade"] is None
            and set(portable["cases"]) == set(detailed["cases"]) == {"oracle", "nop"},
            "A different reconstruction qualification or roster was supplied")
    spec = compile_expectations(sources, WORLDS)
    world, expected, frozen, _ = _world(Sources(), WORLDS)
    out = {}
    for agent, row in detailed["cases"].items():
        summary = portable["cases"][agent]
        require({key: value for key, value in row.items() if key != "bound_sources"}
                == {key: summary[key] for key in row if key != "bound_sources"}
                and all(row["bound_sources"][key] == ref for key, ref in summary["key_sources"].items()),
                "The detailed fresh replay and its independently supplied summary disagree")
        reconstructed = reconstruction_evidence(sources, agent, row, spec)
        entered = attempts.get(agent)
        original = original_evidence(sources, agent, *entered, spec, world, expected, frozen) if entered else None
        out[agent] = join_scopes(spec, agent, original, reconstructed)
    return {
        "format": "researchlab-r9-lineage-join-v1",
        "world_digest": spec["world_digest"], "task_checksum": spec["task_checksum"], "task_lock_digest": spec["task_lock_digest"],
        "exact_frozen_lineage_assertion_ids": spec["covered_roster"], "cases": out,
        "scope_notes": [
            "Independent reconstructed lineage evidence is attributed to the original ID in the audited native graph.",
            "Fresh original protected or tracking evidence and candidate-submitted ordinary lineage are distinct observations.",
            "Matching logical lineage allows raw digests to reflect scoped dependency receipt identities after each body is independently checked.",
            "A valid no-work receipt establishes absence of asset lineage without inventing candidate outputs.",
        ],
        "sources": sources.refs, "accepted_task_grade": None, "benchmark_vectors": None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reconstruction-audit", type=Path, default=DEFAULT_REPLAY_REPORT)
    parser.add_argument("--reconstruction-audit-sha256", default=DEFAULT_REPLAY_SHA)
    for agent in ("oracle", "nop"):
        parser.add_argument("--" + agent, type=Path)
        parser.add_argument("--" + agent + "-sha256")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--portable", type=Path)
    args = parser.parse_args()
    attempts = {}
    for agent in ("oracle", "nop"):
        path, digest = getattr(args, agent), getattr(args, agent + "_sha256")
        require(bool(path) == bool(digest), f"Supply both the actual {agent} attempt and its independent report checksum")
        if path:
            attempts[agent] = (path.resolve(), digest)
    joined = audit(args.reconstruction_audit.resolve(), args.reconstruction_audit_sha256, attempts)
    _write(args.output, joined)
    if args.portable:
        _write(args.portable, portable(joined, args.output.resolve()))


def portable(report, detailed):
    cases = {}
    for agent, case in report["cases"].items():
        replay = case["reconstruction"]
        case_original = case["original"]
        cases[agent] = case | {
            "reconstruction": {key: value for key, value in replay.items() if key not in {"durable_asset_lineage", "sources"}},
            "original": {key: value for key, value in case_original.items() if key not in {"durable_asset_lineage", "sources", "history"}}
            if case_original else None,
        }
    return {key: value for key, value in report.items() if key not in {"sources", "cases"}} | {
        "format": "researchlab-r9-lineage-join-summary-v1", "cases": cases,
        "auditor": binding(Path(__file__).resolve()), "full_observation": binding(detailed),
        "necessarily_pending": [
            "Any original lineage evidence must come from its own exact protected capture and actual post-notice archival.",
            "A newly observed original trial needs a reconstruction whose native scope attributes itself to that trial. An earlier same-world graph is independent context.",
            "The unchanged schema exposes the ordinary lineage submission path in phase one only. A later qualified protected lineage observation does not add a phase-two ordinary lineage output.",
        ],
    }


if __name__ == "__main__":
    main()
