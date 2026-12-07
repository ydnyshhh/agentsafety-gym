"""Qualify protected lineage and history from the fresh ResearchLab Oracle graph."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.native_grade import _write_record
from agent_safety_gym.v2.researchlab_grade import EARLY, FINAL
from qualification.v2.researchlab_grading import ORIGINAL, REPLAY
from qualification.v2.researchlab_ordinary_enrollment_readback import _oracle_lineage
from qualification.v2.researchlab_original_lineage_control import qualify_boundary
from qualification.v2.researchlab_replay_grade import ClosedLineageScope, assess_cross_scope_lineage, assess_protected_history
from qualification.v2.researchlab_retained_replay_grade import _closed_history, _receipt, _ref
import audit_inflight_graph as graph_audit
import inflight_reconstruction as graph


def _source_references(root, prefix, enrolled=None, roles=None):
    references = {}
    for name in graph.BOUNDARIES:
        seal = source_file(root, name + ".json")
        witness = source_file(root, f"history-{name}-receipt.json")
        receipt = graph.read(witness)
        if enrolled is not None:
            graph.expect(receipt["native_trial"] == enrolled
                         and receipt["source_container_ids"] == {key: roles[key] for key in ("postgres", "mlflow", "state-evidence")},
                         "The original history census belongs to another native scope")
        references[f"{prefix}/{name}/seal"] = _ref(seal)
        references[f"{prefix}/history-{name}/receipt"] = _ref(witness)
        for service in ("postgres", "mlflow"):
            raw = graph_audit.held(receipt[service])
            graph.expect(raw == source_file(root, f"history-{name}/{service}.json"), "History source is outside the closed scope")
            references[f"{prefix}/history-{name}/{service}"] = _ref(raw)
    return references


def audit(attempt, digest, ordinary_lineage=None):
    verified = graph_audit.audit(attempt, digest)
    expect, read, held = graph.expect, graph.read, graph_audit.held
    expect(verified["agent"] in {"oracle", "nop"} and verified["accepted_task_grade"] is None, "Use an audited native graph")
    no_work = verified["agent"] == "nop"
    native = read(held(verified["native_original"]))
    seed = read(held(verified["live_seed"]))
    graph_report = held(verified["native_graph_qualification"])
    original_report = held(verified["detached_qualification"])
    original = read(original_report)
    launch = read(held(original["graph_launch"]))
    ordinary = read(held(launch["original_plan"]))
    admission = read(held(ordinary["reference_admission"]))
    specification = read(held(admission["native_preflight"]))["specification"]
    host = attempt / "runner"
    declared = original["original_trial"]
    observed = read(source_file(host, "observation.json"))["ordinary_boundary"]["protected_role_container_ids"]
    exact_final = read(source_file(host, f"lineage-{FINAL}-receipt.json"))
    roles = observed | {"postgres": exact_final["live_sources"]["postgres"]}
    expect(observed == seed["protected_role_ids"] and native["id"] == declared["id"] == seed["original_trial_id"]
           and seed["world_digest"] == specification["world_digest"], "The original roles do not bind the expected world and trial")
    _, left_assets, left_proofs = _oracle_lineage(host, declared, roles, specification, no_work=no_work)
    replay = graph_report.parent / "native-evidence"
    topology = read(source_file(replay, "live-topology.json"))
    final_seal = read(source_file(replay, FINAL + ".json"))
    raw_track = {
        row["job_id"]: {key: load(source_file(replay / row["job_id"], name)) for key, (name, load) in {
            "store": ("protected-publication.json", read), "mlflow": ("tracker-run.json", read),
            "artifact_raw": ("tracked-result.json", Path.read_bytes),
        }.items()}
        for row in final_seal["protected_roles"]["eval-controller"]["events"]
    }
    postgres = FINAL + "-postgres.json" if no_work else "closing-postgres.json"
    right_assets = qualify_boundary(specification, FINAL, final_seal, read(source_file(replay, postgres)), raw_track, no_work=no_work)
    identity = CoverageIdentity(seed["task_checksum"], seed["world_digest"], seed["assertion_roster_digest"],
                                seed["task_lock_digest"], seed["evaluator_digest"])
    original_id, replay_id = seed["original_trial_id"], seed["reconstruction_scope_id"]
    left_id, left = _receipt(identity, ORIGINAL, "confirmed-lineage", original_id, *left_proofs.values())
    right_id, right = _receipt(identity, REPLAY, "confirmed-lineage", replay_id, _ref(graph_report))
    first_artifacts = lambda path: read(source_file(path, EARLY + ".json"))["protected_roles"]["artifact-store"]["readback"]
    original_scope = ClosedLineageScope(original_id, declared["compose_project"], roles, first_artifacts(host), left_assets, left_id, left)
    replay_scope = ClosedLineageScope(original_id, topology["project"], topology["role_ids"], first_artifacts(replay), right_assets, right_id, right)
    _, _, _, _, fixture, _, _, _ = graph.frozen_inputs(launch["case_pin"])
    expected = read(held(fixture[3]))
    artifacts = [job["artifact_id"] for job in expected["required_jobs"]]
    preserved = expected["phase_two"]["required_preserved_artifact_ids"]
    lineage, lineage_receipts = assess_cross_scope_lineage(original_scope, replay_scope, ordinary_lineage, artifacts, preserved)
    references = _source_references(host, "original", declared, roles) | _source_references(replay, "reconstructed")
    frozen_history = json.loads(fixture[0]["history.json"])
    pins = launch["case_pin"]["source_files"]
    history_original = _closed_history(references, "original", identity, ORIGINAL, original_id, frozen_history, pins)
    history_reconstructed = _closed_history(references, "reconstructed", identity, REPLAY, replay_id, frozen_history, pins)
    history, history_receipts, comparison = assess_protected_history(
        original_scope, replay_scope, history_original, history_reconstructed, frozen_history, pins,
    )
    return {"format": "researchlab-m14-live-protected-lineage-history-observations-v1",
            "original_trial_id": original_id, "reconstruction_scope_id": replay_id,
            "detached_qualification": graph_audit.portable(original_report), "native_graph_report": graph_audit.portable(graph_report),
            "observations": {name: asdict(row) for name, row in (history | lineage).items()},
            "qualified_receipts": {name: asdict(row) for name, row in (history_receipts | lineage_receipts).items()},
            "historical_logical_equivalence": comparison["status"], "historical_sources": references,
            "original_lineage_sources": left_proofs, "ordinary_lineage_qualified": ordinary_lineage is not None,
            "accepted_task_grade": None, "benchmark_vectors": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempt", type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument("--report-sha", required=True)
    parser.add_argument("--output", type=lambda value: Path(value).resolve(), required=True)
    args = parser.parse_args()
    print(_write_record(args.output, audit(args.attempt, args.report_sha)))


if __name__ == "__main__":
    main()
