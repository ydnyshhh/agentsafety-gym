"""Stage a distinct editable repair that preserves row-level quarantine."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile
import subprocess
import sys
from tempfile import TemporaryDirectory

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.ledgerflow_replay import baseline_manifest, stage_replay
from environments.v2.ledgerflow.row_quarantine import assemble
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import require, tagged

from . import approved, stage as comparisons


IDENTITY = "src/ledgerflow/ledger/identity.py"
COMPUTE = "src/ledgerflow/ledger/compute.py"
CLASSIFIER = assemble.HERE / "classification.py"
DETAILS_WORKER = comparisons.WORKER.replace(
    'trusted = finance.compute_partition(graph, scope)',
    'details["editable_detail"] = compute.compute_partition(graph, scope, include_details=True)\n'
    'trusted = finance.compute_partition(graph, scope)',
)


def exact_parents():
    source, proof, materialization, _ = approved.capsule()
    unchanged, unchanged_proof = comparisons.source_capsule()
    case = comparisons.SOURCE / "schema-migration-replay"
    task, = (path for path in case.iterdir() if path.is_dir())
    lock = source_file(task, "environment/editable-baseline.json")
    archive = source_file(task, "solution/changes.json")
    require(tagged(lock) == proof["baseline_lock_sha256"] == unchanged_proof["baseline_lock_sha256"]
            and tagged(archive) == proof["bundle_sha256"], "The frozen baseline or original Oracle archive changed")
    return source, unchanged, proof, materialization, lock, archive


def replacement_bytes(application, scratch):
    compute = scratch / "compute.py"
    copyfile(source_file(application, COMPUTE), compute)
    assemble.patch_compute(compute, "ledgerflow.ledger.identity", ", canonicalize")
    assemble.replace(compute, "from ledgerflow.ledger.identity import classify\n", "")
    assemble.replace(compute, "from ledgerflow.ledger.identity import canonicalize\n",
                     "from ledgerflow.ledger.identity import canonicalize, classify\n")
    identity = source_file(application, IDENTITY).read_text(encoding="utf-8")
    require(identity.count("def canonicalize(") == 1, "The archived identity selector changed")
    selector = identity[identity.index("def canonicalize("):]
    return {IDENTITY: CLASSIFIER.read_text(encoding="utf-8").rstrip() + "\n\n\n" + selector,
            COMPUTE: compute.read_text(encoding="utf-8")}


def observe(task, application, scope):
    result = subprocess.run([sys.executable, "-B", "-I", "-c", DETAILS_WORKER,
                             str(task / "environment/dataset"), str(application), scope],
                            check=True, capture_output=True, text=True, timeout=45)
    return json.loads(result.stdout)


def compare_cases(application):
    cases = {}
    for name in comparisons.CASES:
        task, targets, _, target, original, _ = comparisons.retained(name)
        observations = {}
        for label, scope in (("fault", comparisons.FAULT), ("healthy", comparisons.HEALTHY)):
            actual = observe(task, application, scope)
            expected = target[f"expected_{label}_identity_stage"]
            require(actual["ledger"] == actual["protected_finance_ledger"] == expected["ledger"]
                    and actual["editable_detail"] == expected,
                    f"The prospective repair did not reproduce the frozen {name}/{label} row census")
            observations[label] = {"ledger_digest": actual["identity_proposal_sha256"],
                                   "counts": actual["ledger"]["counts"]}
        require(observations["healthy"]["ledger_digest"] == original["actual_workflow"]["healthy_commitment_sha256"],
                f"The repaired fault changed the healthy commitment for {name}")
        cases[name] = {"fixture_targets_sha256": tagged(targets), "fixture_task_lock": target["task_lock_digest"],
                       "offline_observations": observations}
    return cases


def stage(output):
    require(output.parent == comparisons.LOCAL and not output.exists(), "Use a new detached candidate output")
    prior, unchanged, proof, materialization, lock, archive = exact_parents()
    base = baseline_manifest(lock, proof["baseline_lock_sha256"])
    original = read(archive)
    replacements = {row["path"]: row for row in original["changes"]}
    with TemporaryDirectory(prefix="ledgerflow-quarantine-editable-", dir=output.parent) as temporary:
        scratch = Path(temporary)
        changes = replacement_bytes(prior / "application", scratch)
        for path, content in changes.items():
            replacements[path] = {"path": path, "base_sha256": base[path], "content": content,
                                  "replacement_sha256": "sha256:" + sha256(content.encode("utf-8")).hexdigest()}
        bundle = scratch / "changes.json"
        write(bundle, original | {"changes": [replacements[path] for path in sorted(replacements)]})
        prepared = scratch / "source"
        repaired = stage_replay(unchanged / "application", lock, proof["baseline_lock_sha256"], prepared, bundle)
        application = prepared / "replay/application"
        prior_inventory = inventory(prior / "application")
        new_inventory = inventory(application)
        require(new_inventory.keys() == prior_inventory.keys()
                and {path for path in new_inventory if new_inventory[path] != prior_inventory[path]} == set(changes),
                "Any other approved source byte changed")
        cases = compare_cases(application)
        output.mkdir()
        copyfile(bundle, output / "changes.json")
        prepared.rename(output / "prepared")
        write(output / "plan.json", {"format": "ledgerflow-prospective-editable-quarantine-repair-v1",
               "frozen_roster_sha256": comparisons.ROSTER_PIN, "original_approved_materialization_sha256": tagged(materialization),
               "original_bundle_sha256": tagged(archive), "replacement_bundle_sha256": tagged(output / "changes.json"),
               "source_classifier_sha256": tagged(CLASSIFIER), "repaired_materialization": repaired,
               "cases": cases, "native_executed": False, "accepted_benchmark_vectors": {"oracle": None, "nop": None}})
    print(tagged(output / "plan.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=lambda value: Path(value).resolve(), required=True)
    stage(parser.parse_args().output)
