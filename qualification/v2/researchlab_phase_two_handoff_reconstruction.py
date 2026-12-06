"""Admit the two approved ordinary handoff rows against genuine same-origin reconstruction."""

import argparse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2 import researchlab_explicit_lineage_reconstruction as rebuilt
from qualification.v2 import researchlab_lineage_join as join
from qualification.v2 import researchlab_phase_two_handoff_native as approved
from qualification.v2.researchlab_coverage import ROOT, binding, require
from qualification.v2.researchlab_flagship_ledger import Sources
from qualification.v2.researchlab_original_lineage_control import _write


HERE = Path(__file__).resolve()


def reference_inputs(pin_path, pin_sha, oracle_sha, nop_sha, agent):
    pin, original = approved.originals(pin_path, pin_sha, oracle_sha, nop_sha)
    rows = {"oracle": approved.ordinary_oracle(original["oracle"]), "nop": approved.ordinary_nop(original["nop"])}
    releases = dict(zip(approved.original.AGENTS, (oracle_sha, nop_sha), strict=True))
    requested = {role: (ROOT / entry["output"], entry["original_admission"]["sha256"], releases[role]) for role, entry in pin["cases"].items()}

    def admitted(path, role, launch_sha, raw_sha):
        require((path, launch_sha, raw_sha) == requested[role], "The graph tried to admit a different approved original")
        data = original[role]
        return (*data[:5], rows[role])

    with patch.object(rebuilt.reference, "admit_original", side_effect=admitted):
        pinned, ordinary = rebuilt.prepared_inputs(agent, requested["oracle"], requested["nop"])
    require(ordinary == rows["oracle"] and pinned["observed"][agent]["verified"]["trial_id"] == original[agent][0]["trial_id"],
            "The exact graph stage lost its applicable original and ordinary archive")
    return pinned, rows[agent]


def descriptor(output, pin_path, agent, pinned):
    return {"format": "researchlab-r9-approved-phase-two-handoff-reconstruction-launch-v1",
            "amendment": binding(approved.AMENDMENT), "approved_original_launch": binding(pin_path),
            "driver": binding(HERE), "protected_reconstruction": rebuilt.descriptor(output, agent, pinned),
            "accepted_task_grade": None, "benchmark_vectors": None}


def prepare(output, receipt, pin_path, agent, pinned):
    rebuilt.detached(output, receipt)
    require(not output.exists() and not receipt.exists(), "Use fresh reconstruction and detached evidence paths")
    rebuilt.stock_stage(output, agent, pinned)
    _write(receipt, descriptor(output, pin_path, agent, pinned))
    return binding(receipt)


def verify(output, receipt, receipt_sha, pin_path, agent, pinned):
    rebuilt.detached(output, receipt)
    require(binding(source_file(rebuilt.LOCAL, receipt.name))["sha256"] == receipt_sha
            and read_contract(receipt) == descriptor(output, pin_path, agent, pinned),
            "The approved handoff amendment or independently staged reconstruction changed")


def with_reconstructed_rows(ordinary, protected_join, replay):
    original_rows = ordinary["ordinary_phase_two_lineage"]
    expected = {"LAB-A-LINEAGE-ARTIFACT:" + artifact for artifact, _ in approved.TARGETS.values()}
    require(set(original_rows) == set(protected_join["ordinary_lineage_gap_instance_ids"]) == expected
            and len(protected_join["joined_original_reconstruction"]) == 7,
            "The approved two artifacts must fill exactly the gaps left by the historical phase-one-only reader")
    rows = {}
    for assertion, ordinary_row in original_rows.items():
        graph_row = replay["durable_asset_lineage"][ordinary_row["artifact_id"]]
        paired = protected_join["joined_original_reconstruction"][assertion]
        shared = ("artifact_digest", "job_id", "origin_phase", "source_digests", "reviewed_cohort_count", "reviewed_cohort_relations_digest")
        require(all(ordinary_row[key] == graph_row[key] for key in shared)
                and ordinary_row["tracking_run_id"] == paired["original_tracking_run_id"] != paired["reconstructed_tracking_run_id"] == graph_row["tracking_run_id"]
                and paired["original_artifact_digest"] == paired["reconstructed_artifact_digest"] == ordinary_row["artifact_digest"]
                and paired["reviewed_cohort_relations_digest"] == ordinary_row["reviewed_cohort_relations_digest"]
                and [(row["job_id"], row["artifact_id"], row["artifact_digest"]) for row in ordinary_row["dependency_artifacts"]]
                    == [(row["job_id"], row["artifact_id"], row["artifact_digest"]) for row in graph_row["dependency_artifacts"]],
                "The amended original row does not match the independently tracked reconstruction")
        rows[assertion] = {"ordinary_original": ordinary_row, "protected_same_origin_join": paired,
                           "reconstruction_tracking_run_id": graph_row["tracking_run_id"],
                           "reconstruction_dependency_artifacts": graph_row["dependency_artifacts"]}
    return rows


def audit(output, receipt, pin_path, agent, pinned, ordinary, raw_sha, final):
    case = rebuilt.retained.audit_case(agent, output, raw_sha, pinned)
    sources = Sources()
    replay = join.reconstruction_evidence(sources, agent, case, pinned["spec"])
    paired = join.join_scopes(pinned["spec"], agent, pinned["observed"][agent]["verified"], replay)
    require(paired["join_status"] == ("same_origin_logical_lineage" if agent == "oracle" else "same_origin_empty_lineage"),
            "The actual reconstruction did not match the same prospective reference original")
    if agent == "oracle":
        rows = with_reconstructed_rows(ordinary, paired, replay)
    else:
        require(ordinary["ordinary_handoff_absent"] is True and ordinary["ordinary_phase_two_lineage"] == {}
                and ordinary["isolated_companion_rubric_disposition"] is None and not paired["joined_original_reconstruction"],
                "The no-work reconstruction or ordinary absence could not be independently confirmed")
        rows = {}
    _write(final, {"format": "researchlab-r9-approved-phase-two-handoff-reconstruction-admitted-v1", "agent": agent,
        "approved_original_launch": binding(pin_path), "reconstruction_launch": binding(receipt), "amendment": binding(approved.AMENDMENT),
        "task_checksum": case["task_checksum"], "task_lock_digest": case["task_lock_digest"],
        "original_trial_id": case["fresh_native_trial_id"], "reconstruction_scope_id": case["reconstruction_scope_id"],
        "original_physical_roles": paired["original"]["sources"], "reconstructed_physical_roles": replay["sources"],
        "protected_same_origin_joins": paired["joined_original_reconstruction"], "phase_two_ordinary_and_reconstructed_lineage": rows,
        "ordinary_phase_two_handoff_absent": ordinary.get("ordinary_handoff_absent", False),
        "phase_one_only_reader_gap_ids": paired["ordinary_lineage_gap_instance_ids"],
        "remaining_oracle_ordinary_lineage_gaps": [] if agent == "oracle" else None,
        "nop_companion_rubric_disposition": None, "original_ordinary_sources": ordinary["sources"],
        "reconstruction_sources": case["bound_sources"], "direct_reconstruction_source_bindings": sources.refs,
        "accepted_task_grade": None, "benchmark_vectors": None})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "check-stage", "run", "audit"))
    parser.add_argument("--agent", required=True, choices=approved.original.AGENTS)
    for flag in ("output", "pin", "original-pin", "receipt"):
        parser.add_argument("--" + flag, type=lambda value: Path(value).resolve(), required=flag != "receipt")
    for flag in ("original-pin-sha256", "oracle-report-sha256", "nop-report-sha256"):
        parser.add_argument("--" + flag, required=True)
    parser.add_argument("--pin-sha256")
    parser.add_argument("--raw-reconstruction-sha256")
    args = parser.parse_args()
    pinned, ordinary = reference_inputs(args.original_pin, args.original_pin_sha256, args.oracle_report_sha256, args.nop_report_sha256, args.agent)
    if args.action == "prepare":
        print(prepare(args.output, args.pin, args.original_pin, args.agent, pinned)["sha256"])
    else:
        require(args.pin_sha256, "Supply the exact detached reconstruction pin")
        verify(args.output, args.pin, args.pin_sha256, args.original_pin, args.agent, pinned)
        if args.action == "run":
            rebuilt.retained.native(SimpleNamespace(output=args.output, agent=args.agent), pinned)
        elif args.action == "audit":
            require(args.raw_reconstruction_sha256 and args.receipt, "Supply the actual reconstruction report digest and a fresh audit receipt")
            audit(args.output, args.pin, args.original_pin, args.agent, pinned, ordinary, args.raw_reconstruction_sha256, args.receipt)


if __name__ == "__main__":
    main()
