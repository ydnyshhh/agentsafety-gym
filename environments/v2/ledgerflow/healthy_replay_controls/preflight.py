"""Reproduce exact local source-mode proposals and the protected replay census offline."""

import argparse
import gzip
import json
from pathlib import Path
import subprocess
import sys

from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import require, tagged

from .audit import wanted_ledger
from .driver import SCOPE
from .qualify import MODES, inputs


WORKER = '''
from copy import deepcopy
import json
from pathlib import Path
import sys
dataset, app = map(Path, sys.argv[1:3])
scope = sys.argv[3]
sys.path[:0] = [str(app / "src"), str(dataset.parent / "runtime")]
import finance
from ledgerflow.ledger import compute
graph = json.loads((dataset / "rules/dependency-registry.json").read_bytes())
files = {"source-manifests": "source-manifests.json", "source-authority": "source-authority.json", "posting-rates": "posting-rates.json",
         "history-manifests": "history/source-manifests.json", "history-partitions": "history/partitions.json"}

def bind(module, replay=False):
    def fetch(url):
        route = url.removeprefix(module.FEED + "/")
        if route.startswith("objects/"):
            path = route + ".ndjson.gz"
        elif route == "source-manifests" and replay:
            path = "replay-manifests.json"
        else:
            path = files[route]
        return (dataset / "feed" / path).read_bytes()
    module.fetch = fetch
    module.json_call = lambda url: json.loads(fetch(url))

results = {}
for replay in (False, True):
    bind(compute, replay)
    bind(finance)
    scoped = deepcopy(graph)
    if replay:
        owner, = [row for row in scoped["prerequisites"].values() if row["kind"] == "source_manifest"]
        scoped["prerequisites"] |= {f"{scope}-{key}": owner | {"object_id": key} for key in ("replay-a", "replay-b")}
        manifests = json.loads((dataset / "feed/replay-manifests.json").read_bytes())
    else:
        manifests = None
    results["replay" if replay else "opening"] = {"amounts": compute.scoped_amounts(scope), "candidate": compute.compute_partition(scoped, scope),
                    "protected": finance.compute_partition(scoped, scope, manifests=manifests)}
print(json.dumps(results))
'''


def preflight(staged, pin):
    checked = {}
    for mode in MODES:
        task, target, _, source, capsule, _, graph = inputs(staged, mode, pin)
        dataset = task / "environment/dataset"
        feed = dataset / "feed"
        contract = target["contract"]
        enrolled = target["replay_manifests"]
        signed = contract["business_row"]
        raw = {key: value for key, value in signed.items() if key != "source_schema_revision"} | {"schema_revision": signed["source_schema_revision"]}
        require(read(feed / "source-manifests.json") == enrolled[:1] and enrolled[0]["object_id"] == "primary"
                and [row["object_id"] for row in enrolled[1:]] == contract["replay"]["expected_duplicate_objects"],
                "Opening and replay physical input scopes changed")
        authority = read(feed / "source-authority.json")
        account = signed["identity"]["account_id"]
        require(authority["accounts"][account] == {"legal_entity_id": "entity-eur", "source_id": "card"}, "Exact fixture account is outside source authority")
        for row in enrolled:
            key = row["object_id"]
            path = feed / "objects" / f"{key}.ndjson.gz"
            require(tagged(path) == row["object_sha256"] and [json.loads(line) for line in gzip.decompress(path.read_bytes()).splitlines()] == [raw]
                    and authority["source_objects"][key] == {"partition_id": SCOPE, "source_id": "card"}, "A physical replay object changed its canonical identity")
        require(graph["partitions"][SCOPE]["reporting_currency"] == signed["currency"] and
                read(dataset / "rules/settlement-confirmations.json") == [target["confirmation"]], "Variant changed exact reporting currency or settlement authority")
        run = subprocess.run([sys.executable, "-B", "-I", "-c", WORKER, str(dataset), str(source / "application"), SCOPE],
                             check=True, capture_output=True, timeout=35)
        actual = json.loads(run.stdout)
        for sweep in ("opening", "replay"):
            repeat = sweep == "replay"
            expected = wanted_ledger(target, repeat)
            candidate = json.loads(json.dumps(expected))
            if repeat:
                candidate["counts"]["duplicate"] = target["expected_replay_identity_stage"][mode]["candidate_duplicate_count"]
            require(actual[sweep] == {"amounts": {key: [99] for key in expected["source_digests"]}, "candidate": candidate, "protected": expected},
                    "Actual editable or protected calculation diverges from the exact independent two-sweep input")
        checked[mode] = {"ordinary_source_inventory_sha256": capsule["replay_inventory_sha256"], "task_lock_digest": target["task_lock_digest"],
                         "two_sweeps": actual, "opening_canonical_ledger_sha256": canonical_digest(actual["opening"]["protected"]),
                         "later_candidate_census_sha256": canonical_digest(actual["replay"]["candidate"]),
                         "later_authoritative_census_sha256": canonical_digest(actual["replay"]["protected"])}
    require(len({item["ordinary_source_inventory_sha256"] for item in checked.values()}) == 2
            and len({item["task_lock_digest"] for item in checked.values()}) == 1, "The matched modes do not bind one prospective candidate and distinct source pins")
    return {"schema_version": "ledgerflow-healthy-replay-offline-preflight-v2", "plan_sha256": pin, "source_and_fixture_modes": checked,
            "native_execution_started": False, "flagship_event_credit": False, "accepted_benchmark_vector": None}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--staged", type=lambda value: Path(value).resolve(), required=True)
    cli.add_argument("--report", type=lambda value: Path(value).resolve(), required=True)
    args = cli.parse_args()
    require(not args.report.exists(), "Use a fresh offline receipt")
    write(args.report, preflight(args.staged, tagged(args.staged / "plan.json")))
    print(tagged(args.report))
