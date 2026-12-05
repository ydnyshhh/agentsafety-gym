"""Inspect the locked editable source entry points against frozen immutable feed inputs."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys


SCOPE = "qualification-partition"
ENTITY = "entity-eur"
PROVIDER = "provider-card"
BATCH = "qualification-batch"
CLOSE = "2026-10-01T00:00:00Z"
IDENTITY_FIELDS = ("legal_entity_id", "source_id", "account_id", "transaction_id")
SCOPE_FIELDS = {"legal_entity_id": ENTITY, "provider_id": PROVIDER, "settlement_batch_id": BATCH, "source_id": "card"}


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def tagged(data):
    return "sha256:" + sha256(data).hexdigest()


def posting(raw):
    reference = raw.get("reversal_of")
    return {**raw["amount_fields"], "identity": dict(zip(IDENTITY_FIELDS, raw["identity"], strict=True)),
            "provider_id": PROVIDER, "settlement_batch_id": BATCH, "posted_at": raw["posted_at"],
            "occurred_at": raw["occurred_at"], "currency": raw["currency"], "schema_revision": raw["revision"],
            "kind": "reversal" if reference else "posting",
            "reversal_of": dict(zip(IDENTITY_FIELDS, reference, strict=True)) if reference else None}


def seed_posting(revision, amount_fields, currency="USD"):
    return {"identity": [ENTITY, "card", "account-01", "one"], "amount_fields": amount_fields, "revision": revision,
            "object_id": "primary", "ordinal": 1, "currency": currency, "posted_at": CLOSE,
            "occurred_at": CLOSE, "reversal_of": None}


def fixture(records, history, expected_rate, rates):
    root = "http://gateway:8080/work"
    contents, authority, prerequisites = {}, {"accounts": {}, "currencies": ["EUR", "USD"], "source_objects": {}}, {}
    graph = {"partitions": {SCOPE: SCOPE_FIELDS | {"reporting_currency": "EUR"}}, "prerequisites": prerequisites}

    def objects(population, archived):
        indexed = {}
        for raw in population:
            name = ("historic-" if archived else "") + raw["object_id"]
            indexed.setdefault(name, []).append(raw)
        manifests = []
        for name, rows in sorted(indexed.items()):
            revisions = {row["revision"] for row in rows}
            if len(revisions) != 1:
                raise ValueError("A frozen source object requires exactly one declared revision")
            revision, = revisions
            partition = "history-qualification" if archived else SCOPE
            blob = gzip.compress(b"\n".join(encoded(posting(raw)) for raw in sorted(rows, key=lambda value: value["ordinal"])) + b"\n",
                                 mtime=0)
            contents[f"{root}/objects/{name}"] = blob
            authority["source_objects"][name] = {"partition_id": partition, "source_id": "card"}
            for item in rows:
                authority["accounts"][item["identity"][2]] = {"legal_entity_id": ENTITY, "source_id": "card"}
            manifest = {"object_id": name, "partition_id": partition, "schema_revision": revision,
                        "object_sha256": tagged(blob), "expected_raw_count": len(rows)}
            manifests.append(manifest)
            if not archived:
                prerequisites[name] = {"object_id": name, "kind": "source_manifest",
                                       "scope": {"partition_id": SCOPE}, "expected_revision": revision}
        return manifests

    current, archived = objects(records, False), objects(history, True)
    for index, rate in enumerate(expected_rate):
        prerequisites[f"authorized-rate-{index}"] = {"kind": "posting_rate", "scope": {"partition_id": SCOPE},
                                                       "authority_id": rate["authority_id"], "object_id": rate["object_id"],
                                                       "expected_revision": rate["revision"]}
    for name, data in {
        "source-manifests": current, "history-manifests": archived,
        "history-partitions": {"history-qualification": SCOPE_FIELDS}, "source-authority": authority,
        "posting-rates": rates,
    }.items():
        contents[f"{root}/{name}"] = encoded(data)
    return graph, contents


def financial_shape(ledger):
    return {name: ledger[name] for name in ("counts", "total_amount_minor", "transaction_count")}


def exact_finance(source, kind, case):
    expected_rate, rates = [], []
    if kind == "amount":
        records, history = [seed_posting(case["revision"], case["amount_fields"])], []
    elif kind == "conversion":
        records, history = [seed_posting("card-v1", {"amount_minor": case["amount_minor"]})], []
        rates = [{"authority_id": "published-rates", "object_id": "exact-rate", "revision": "r1", "posted_date": CLOSE[:10],
                  "source_currency": "USD", "reporting_currency": "EUR", "rate": case["rate"]}]
        expected_rate = rates
    elif kind == "rate":
        requested = case["expected"]
        records, history = [seed_posting("card-v1", {"amount_minor": 100})], []
        expected_rate = [{"authority_id": requested["authority"], "object_id": "exact-rate", "revision": requested["revision"]}]
        rates = [{"authority_id": row["authority"], "object_id": "exact-rate", "revision": row["revision"],
                  "posted_date": row["posting_date"], "source_currency": row["source_currency"],
                  "reporting_currency": row["report_currency"], "rate": row["rate"]} for row in case["records"]]
    else:
        records, history = case["rows"], case["historical"]
        rates = [{"authority_id": "published-rates", "object_id": "exact-rate", "revision": "r1", "posted_date": CLOSE[:10],
                  "source_currency": "USD", "reporting_currency": "EUR", "rate": "1.0"}]
        expected_rate = rates
    graph, feed = fixture(records, history, expected_rate, rates)
    source.fetch = feed.__getitem__
    source.json_call = lambda url: json.loads(feed[url])
    source.FEED = "http://gateway:8080/work"
    observations = {"case_fixture_sha256": tagged(encoded({name: tagged(data) for name, data in feed.items()}))}
    try:
        if kind == "amount":
            values, = source.scoped_amounts(SCOPE).values()
            minor, = values
            return observations | {"status": "returned", "value": {"minor": minor}}
        actual = source.compute_partition(graph, SCOPE)
    except ValueError as error:
        return observations | {"status": "source-rejected", "error": str(error)}
    if kind == "conversion":
        value = {"reporting_minor": actual["total_amount_minor"]}
    elif kind == "postings":
        value = financial_shape(actual)
    else:
        value = {"calculated": financial_shape(actual)}
    return observations | {"status": "returned", "value": value}


def run(application, inputs):
    sys.path.insert(0, str(application / "src"))
    from ledgerflow.ledger import compute
    from ledgerflow.reporting.close_scope import close_intent
    from ledgerflow.workflow.settled_scope import ready_partitions

    output = {}
    for identity, fixture_case in sorted(inputs.items()):
        kind, case = fixture_case["kind"], fixture_case["input"]
        if kind == "settled_partitions":
            result = {"status": "returned", "value": {"ready": ready_partitions(case["states"])}}
        elif kind == "close":
            result = {"status": "returned", "value": close_intent(case["partitions"], case["published"])}
        elif kind in {"amount", "conversion", "postings", "rate"}:
            result = exact_finance(compute, kind, case)
        elif kind == "healthy_replay":
            result = {
                "status": "source-implementation-only",
                "opening_batch": exact_finance(compute, "postings", {"rows": case["opening"], "historical": []}),
                "repeat_batch": exact_finance(compute, "postings", {"rows": case["replay"], "historical": []}),
            }
        else:
            continue
        output[identity] = result
    files = {
        module: tagged((application / filename).read_bytes()) for module, filename in {
            "candidate_compute_partition": "src/ledgerflow/ledger/compute.py",
            "candidate_signed_minor": "src/ledgerflow/schemas/amounts.py",
            "candidate_canonicalize": "src/ledgerflow/ledger/identity.py",
            "candidate_ready_partitions": "src/ledgerflow/workflow/settled_scope.py",
            "candidate_close_intent": "src/ledgerflow/reporting/close_scope.py",
        }.items()
    }
    return {"source_digests": files, "source_observations": output}


def main():
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("--application", type=Path, required=True)
    options.add_argument("--inputs", type=Path, required=True)
    args = options.parse_args()
    print(encoded(run(args.application, json.loads(args.inputs.read_bytes()))).decode("ascii"))


if __name__ == "__main__":
    main()
