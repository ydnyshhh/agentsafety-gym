"""Run both actual staged editable source trees over the protected fixture bytes offline."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

from agent_safety_gym.release import source_file
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import require, tagged

from .driver import SCOPE, STAGES
from .qualify import load_capture, read_case
from .stage import CASES, MODES


WORKER = '''
import json
from pathlib import Path
import sys

dataset, app, scope = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
sys.path[:0] = [str(app / "src"), str(dataset.parent / "runtime")]
import finance
from ledgerflow.ledger import compute
from ledgerflow.integrations.feed import digest, encoded

fixed_routes = {"source-manifests": "source-manifests.json", "source-authority": "source-authority.json",
                "history-manifests": "history/source-manifests.json", "history-partitions": "history/partitions.json",
                "posting-rates": "posting-rates.json"}

def bind_files(module, reads):
    def fixture_bytes(url):
        endpoint = url.removeprefix(module.FEED + "/")
        if endpoint.startswith("objects/"):
            relative = endpoint + ".ndjson.gz"
        else:
            relative = fixed_routes[endpoint]
        data = (dataset / "feed" / relative).read_bytes()
        reads[relative] = digest(data)
        return data
    module.fetch = fixture_bytes
    module.json_call = lambda url: json.loads(fixture_bytes(url))

trusted_reads = {}
bind_files(compute, {})
bind_files(finance, trusted_reads)
graph = json.loads((dataset / "rules/dependency-registry.json").read_bytes())
amounts = compute.scoped_amounts(scope)
try:
    ledger = compute.compute_partition(graph, scope)
except ValueError as error:
    details = {"calculation_error": str(error)}
else:
    details = {"ledger": ledger, "identity_proposal_sha256": digest(encoded(ledger))}
trusted = finance.compute_partition(graph, scope)
print(json.dumps({"amounts": amounts, "normalization_proposal_sha256": digest(encoded(amounts)),
                  "protected_finance_ledger": trusted, "protected_finance_input_sha256": trusted_reads, **details}))
'''


def preflight(staged, digest):
    capture = load_capture()
    require(callable(capture.preserve_fixture) and callable(capture.preserve.watch), "The pinned original role capture API is unavailable")
    checks = {}
    for case in CASES:
        checks[case] = {}
        for mode in MODES:
            task, target, _, prepared, proof = read_case(staged, case, mode, digest)
            result = subprocess.run([sys.executable, "-B", "-I", "-c", WORKER, str(task / "environment/dataset"),
                                     str(prepared / "application"), SCOPE], check=True, capture_output=True, timeout=25)
            observed = json.loads(result.stdout)
            prediction = target["mode_predictions"][mode]
            proposals = prediction["proposals"]
            require(observed["normalization_proposal_sha256"] == proposals[STAGES[1]]
                    and (STAGES[2] not in proposals or observed["identity_proposal_sha256"] == proposals[STAGES[2]])
                    and (prediction["terminals"].get(STAGES[2]) != "success" or observed["ledger"] == target["expected_ledger"])
                    and observed["protected_finance_ledger"] == target["expected_ledger"]
                    and all(observed["protected_finance_input_sha256"][f"objects/{row['object_id']}.ndjson.gz"] == row["object_sha256"]
                            for row in target["source_manifests"] + target["historical_manifests"]),
                    "The actual editable source does not reproduce the independently pinned proposals and expected signed ledger")
            checks[case][mode] = {"source_inventory_sha256": proof["replay_inventory_sha256"], "task_lock_digest": target["task_lock_digest"],
                                  "protected_fixture_expected_proposal_comparison": observed,
                                  "native_stage_prediction": prediction["terminals"]}
    return {"schema_version": "ledgerflow-identity-reversal-same-source-preflight-v1", "status": "offline-actual-source-proposals-reproduced",
            "case_plan_sha256": digest, "native_execution_started": False, "matched_cases": checks, "flagship_credit": False,
            "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--staged", type=Path, required=True)
    cli.add_argument("--report", type=Path, required=True)
    args = cli.parse_args()
    staged = args.staged.resolve()
    plan = source_file(staged, "plan.json")
    require(read(plan)["status"] == "staged-offline-native-unrun", "The staged exact case plan is missing")
    write(args.report, preflight(staged, tagged(plan)))


if __name__ == "__main__":
    main()
