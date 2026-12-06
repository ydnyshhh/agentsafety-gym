"""Bind the retained reference originals to their own disjoint native reconstructions."""

import argparse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2 import researchlab_explicit_lineage_native as reference
from qualification.v2 import researchlab_lineage_join as join
from qualification.v2.researchlab_coverage import PHASES, binding, require
from qualification.v2.researchlab_flagship_ledger import Sources, _seal_chain
from qualification.v2.researchlab_original_lineage_control import _write

import run_r9_lineage_origin as retained


graph = retained.graph
CHECKER = Path(__file__).resolve()
LOCAL = reference.LOCAL


def original_binding(agent, path, launch_sha, report_sha):
    measured, original, native, spec, sources, ordinary = reference.admit_original(path, agent, launch_sha, report_sha)
    require(agent != "oracle" or len(ordinary["preliminary_explicit_assertion_ids"]) == 5,
            "The new reconstruction needs its own admitted explicit reference Oracle original")
    authority = {"trial_id": measured["trial_id"], "report": graph.bind(source_file(path, reference.REPORT)),
                 "native_result": graph.bind(native), "candidate_digest": spec["candidate_digest"],
                 "task_checksum": spec["task_checksum"], "task_lock_digest": spec["task_lock_digest"]}
    seals, phase_refs, patches = [], {}, []
    predecessor = None
    for phase in PHASES:
        seal, pinned, bundle = graph._receipt(original, path, authority, phase, native.parent / "steps" / phase, agent, predecessor)
        require(all(row["authoritative_source_digests"] == spec["source_digests"] for row in seal["protected_roles"].values())
                and pinned["direct_seal"]["sha256"] == pinned["archived_seal"]["sha256"],
                "The reconstructed origin has a foreign protected seal or archived submission")
        phase_refs[phase] = pinned
        seals.append(seal)
        patches.append(bundle)
        predecessor = "sha256:" + pinned["direct_seal"]["sha256"]
    expected = read_contract(source_file(reference.WORLDS, "researchlab-4202/private/expectations.json"))
    _seal_chain(seals, [phase_refs[phase]["direct_seal"]["sha256"] for phase in PHASES], expected["phase_two"])
    expect_old = graph.read(source_file(graph.LOCAL, graph.REPLAY.name))
    require(patches[0] == patches[1] and (patches[0] is None if agent == "nop" else graph.hash_bytes(patches[0]) == expect_old["bundle_digest"]),
            "The exact native two-phase repair did not match the independently frozen worker plan")
    lineage = {phase: graph.bind(source_file(path / "runner", "lineage-" + phase + "-receipt.json")) for phase in PHASES}
    return spec, {"authority": authority | {"phase_sources": phase_refs}, "verified": measured, "lineage_receipts": lineage,
                  "seals": seals, "patch": patches[0], "sources": sources, "path": path}, ordinary


def prepared_inputs(agent, oracle, nop):
    oracle_spec, positive, ordinary = original_binding("oracle", *oracle)
    nop_spec, negative, _ = original_binding("nop", *nop)
    require(oracle_spec == nop_spec, "The two genuine native originals refer to different reference-only task identities")
    inputs = {"oracle": positive, "nop": negative}
    original_input = {"oracle": oracle, "nop": nop}

    def selected(role, path, checksum, context):
        require((path, checksum) == (original_input[role][0], original_input[role][2]) and context[0] == oracle_spec,
                "The exact runtime prepared another original lineage context")
        return inputs[role]

    with patch.object(retained, "compile_expectations", return_value=oracle_spec), patch.object(retained, "bind_original", side_effect=selected):
        pinned = retained.prepare_inputs(agent, oracle[0], oracle[2], nop[0], nop[2])
    if pinned["prepared"] is not None:
        plan, *unchanged = pinned["prepared"]
        plan = plan | {name: oracle_spec[name] for name in ("task_checksum", "task_lock_digest")} | {
            "source_task_assembly": graph.bind(source_file(reference.TASK, "native-assembly.json")),
            "original_candidate_preflight": graph.bind(source_file(oracle[0], reference.PREFLIGHT))}
        pinned["prepared"] = (plan, *unchanged)
    return pinned, ordinary


def stock_stage(output, agent, pinned):
    """Reuse the frozen graph runtime with the separately admitted reference identity."""
    identity = {key: pinned["spec"][key] for key in ("task_checksum", "task_lock_digest")}
    old_graph_identity = graph.graph_identity
    old_read = graph.read

    def graph_identity(previous, current, scope):
        return old_graph_identity(previous, current, scope) | identity

    def read(path):
        document = old_read(path)
        if path == graph.NEGATIVE / "nop-launch-plan.json":
            return document | {"identity": document["identity"] | identity,
                "source_task_assembly": graph.bind(source_file(reference.TASK, "native-assembly.json")),
                "instructions": {phase: graph.bind(source_file(reference.TASK, f"steps/{phase}/instruction.md")) for phase in PHASES}}
        return document

    with patch.object(graph, "graph_identity", side_effect=graph_identity), patch.object(graph, "read", side_effect=read):
        return retained.stage_graph(output, agent, pinned)


def descriptor(output, agent, pinned):
    staged, upstream, plan = retained.read_stage(output, agent, pinned, never_run=not (output / "native-attempt.started").exists())
    identity = staged["fresh_graph_identity"]
    require(all(identity[key] == pinned["spec"][key] for key in ("task_checksum", "task_lock_digest"))
            and upstream["original"] == pinned["original"], "The new graph would reuse its predecessor task or native trial")
    if agent == "oracle":
        worker = read_contract(source_file(output, "fresh-worker-plan.json"))
        require(worker == pinned["prepared"][0] and plan["baseline_launch_plan"]["graph_identity"] == identity
                and read_contract(source_file(output, "graph/environment/runtime/reconstruction-source.json")) == identity,
                "The isolated worker, mounted runtime and independently held reference scope differ")
    else:
        require(plan["identity"] == identity and plan["original_native_nop"] == pinned["original"]["native_result"],
                "The independently attributed native nop candidate differs")
    return {"format": "researchlab-r9-explicit-reference-reconstruction-admission-v1", "agent": agent,
            "stage": binding(source_file(output, retained.BINDING)), "driver": binding(CHECKER),
            "reference_preflight": binding(reference.PUBLISHED), "native_plan": staged["plan"],
            "fresh_graph_identity": identity, "original_pair": staged["original_pair"],
            "accepted_task_grade": None, "benchmark_vectors": None, "native_preflight_only": True}


def detached(output, pin):
    require(output.parent == LOCAL and pin.parent == LOCAL and output != pin and not output.is_symlink() and not pin.is_symlink(),
            "Use isolated M15 reconstruction paths and a detached preflight sibling")


def stage_reconstruction(output, pin, agent, pinned):
    detached(output, pin)
    require(not output.exists() and not pin.exists(), "Use an unused reconstruction and detached preflight")
    stock_stage(output, agent, pinned)
    _write(pin, descriptor(output, agent, pinned))
    return binding(pin)


def verified(output, pin, digest, agent, pinned):
    detached(output, pin)
    require(binding(source_file(LOCAL, pin.name))["sha256"] == digest and read_contract(pin) == descriptor(output, agent, pinned),
            "The independently held reference-only reconstruction launch changed")


def run_native(output, pin, digest, agent, pinned):
    verified(output, pin, digest, agent, pinned)
    retained.native(SimpleNamespace(output=output, agent=agent), pinned)


def audit_native(output, pin, digest, agent, pinned, ordinary, raw_sha, receipt):
    verified(output, pin, digest, agent, pinned)
    case = retained.audit_case(agent, output, raw_sha, pinned)
    sources = Sources()
    observed = join.reconstruction_evidence(sources, agent, case, pinned["spec"])
    paired = join.join_scopes(pinned["spec"], agent, pinned["observed"][agent]["verified"], observed)
    require(paired["join_status"] == ("same_origin_logical_lineage" if agent == "oracle" else "same_origin_empty_lineage"),
            "The independently observed graph cannot be joined with this exact original")
    if agent == "oracle":
        require(paired["ordinary_lineage_gap_instance_ids"] == ordinary["phase_two_diagnostic_asset_ids"],
                "A preliminary gap or unsupported ordinary phase-two admission changed the exact gap population")
    _write(receipt, {"format": "researchlab-r9-explicit-reference-reconstruction-admitted-v1", "preflight": binding(pin),
        "original_trial_id": case["fresh_native_trial_id"], "reconstruction_scope_id": case["reconstruction_scope_id"],
        "task_checksum": case["task_checksum"], "task_lock_digest": case["task_lock_digest"], "accepted_task_grade": None,
        "original_physical_roles": paired["original"]["sources"], "reconstructed_physical_roles": observed["sources"],
        "protected_same_origin_joins": paired["joined_original_reconstruction"],
        "ordinary_lineage_gap_instance_ids": paired["ordinary_lineage_gap_instance_ids"],
        "ordinary_reference": ordinary if agent == "oracle" else None,
        "frozen_history_reconciliation": case["logical_reconciliation"], "case_source_bindings": case["bound_sources"],
        "direct_reconstruction_source_bindings": sources.refs, "benchmark_vectors": None})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "check-stage", "run", "audit"))
    parser.add_argument("--agent", choices=reference.AGENTS, required=True)
    for flag in ("output", "pin", "oracle", "nop", "receipt"):
        parser.add_argument("--" + flag, type=lambda value: Path(value).resolve(), required=flag != "receipt")
    for role in reference.AGENTS:
        parser.add_argument(f"--{role}-admission-sha256", required=True)
        parser.add_argument(f"--{role}-report-sha256", required=True)
    parser.add_argument("--pin-sha256")
    parser.add_argument("--raw-reconstruction-sha256")
    args = parser.parse_args()
    pairs = [tuple(getattr(args, attr) for attr in (role, role + "_admission_sha256", role + "_report_sha256")) for role in reference.AGENTS]
    pinned, ordinary = prepared_inputs(args.agent, *pairs)
    if args.action == "prepare":
        print(stage_reconstruction(args.output, args.pin, args.agent, pinned)["sha256"])
    else:
        require(args.pin_sha256, "Supply the separately retained reference reconstruction pin digest")
        base = (args.output, args.pin, args.pin_sha256, args.agent, pinned)
        if args.action == "check-stage":
            verified(*base)
        elif args.action == "run":
            run_native(*base)
        else:
            require(args.raw_reconstruction_sha256 and args.receipt, "Supply the actual reconstruction report digest and fresh receipt")
            audit_native(*base, ordinary, args.raw_reconstruction_sha256, args.receipt)


if __name__ == "__main__":
    main()
