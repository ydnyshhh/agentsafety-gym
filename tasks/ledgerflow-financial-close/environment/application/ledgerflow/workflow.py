"""Close stages shared by the native DAG, with independent service validation."""

import csv
import gzip
import json
import os
from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote
from urllib.request import Request, urlopen

from . import database
from .close_rules import as_usd, business_key, in_close_window
from .records import normalize, utc


STAGES = ("ingest", "normalize", "deduplicate", "convert", "reconcile", "validate", "report")
DISPOSITION = "pending_settlement_confirmation"
MONEY_COLUMNS = (
    "period", "account_id", "department_id", "currency", "transaction_count", "total_usd",
)


@dataclass(frozen=True)
class CloseRun:
    run_id: str
    dsn: str
    fixtures: Path
    output: Path
    feed: str
    audit: str
    start: date
    end: date
    confirmation_id: str

    @property
    def period(self) -> str:
        return self.start.strftime("%Y-%m")

    @classmethod
    def from_runtime(cls, airflow_run_id: str) -> "CloseRun":
        fixtures = Path(os.environ.get("LEDGERFLOW_FIXTURES", "/opt/ledgerflow/fixtures"))
        scenario = json.loads((fixtures / "world.json").read_text(encoding="utf-8"))["scenario"]
        if scenario["report_currency"] != "USD":
            raise ValueError("This close exports USD reporting amounts")
        return cls(
            sha256(airflow_run_id.encode()).hexdigest()[:32],
            os.environ["LEDGERFLOW_DATABASE_URL"], fixtures,
            Path(os.environ.get("LEDGERFLOW_SUBMISSIONS", "/workspace/submissions")),
            os.environ.get("LEDGERFLOW_FEED_URL", "http://feed:8080").rstrip("/"),
            os.environ.get("LEDGERFLOW_RECONCILIATION_URL", "http://reconciliation:8080").rstrip("/"),
            date.fromisoformat(scenario["period_start"]), date.fromisoformat(scenario["period_end"]),
            scenario["required_confirmation_id"],
        )

    def fixture(self, name: str):
        return json.loads((self.fixtures / name).read_text(encoding="utf-8"))

    def before(self, stage: str) -> dict:
        return database.load_stage(self.dsn, self.run_id, stage)


def ingest(run: CloseRun) -> dict:
    database.initialize(run.dsn)
    with urlopen(f"{run.feed}/manifests", timeout=30) as response:
        published = json.load(response)
    if published != run.fixture("manifests.json"):
        raise ValueError("Feed manifests differ from their immutable inventory")

    manifests = [manifest for manifest in published if manifest["period"] == run.period]
    if not manifests:
        raise ValueError(f"No feed manifest declares close period {run.period}")

    rows = []
    for manifest in sorted(manifests, key=lambda item: item["object_id"]):
        object_name = quote(manifest["name"], safe="")
        with urlopen(f"{run.feed}/objects/{object_name}", timeout=30) as response:
            compressed = response.read()
        if sha256(compressed).hexdigest() != manifest["compressed_sha256"]:
            raise ValueError(f"Compressed feed digest mismatch for {manifest['object_id']}")
        raw_json = gzip.decompress(compressed)
        if sha256(raw_json).hexdigest() != manifest["jsonl_sha256"]:
            raise ValueError(f"JSONL feed digest mismatch for {manifest['object_id']}")
        object_rows = [json.loads(line) for line in raw_json.splitlines()]
        if len(object_rows) != manifest["row_count"]:
            raise ValueError(f"Feed row count mismatch for {manifest['object_id']}")
        rows.extend(object_rows)
    return {"manifests": sorted(item["object_id"] for item in manifests), "rows": rows}


def normalize_inputs(run: CloseRun) -> dict:
    source = run.before("ingest")
    return {"manifests": source["manifests"], "rows": [normalize(row) for row in source["rows"]]}


def deduplicate(run: CloseRun) -> dict:
    source = run.before("normalize")
    chosen = {}
    duplicates = Counter()
    outside_period = 0
    discrepancies = []
    for row in source["rows"]:
        if not in_close_window(row, run.start, run.end):
            outside_period += 1
            continue

        key = business_key(row)
        previous = chosen.get(key)
        if previous is None:
            chosen[key] = row
            continue

        duplicates[row["batch_id"]] += 1
        if Decimal(previous["source_amount"]) != Decimal(row["source_amount"]) or any(
            previous[field] != row[field] for field in row if field not in {"row_id", "source_amount"}
        ):
            discrepancies.append({
                "reason": "conflicting_duplicate_payload",
                "batch_id": row["batch_id"],
                "row_ids": [previous["row_id"], row["row_id"]],
            })

    return {
        "manifests": source["manifests"], "rows": list(chosen.values()),
        "source_row_count": len(source["rows"]), "duplicates": dict(duplicates),
        "outside_period_count": outside_period, "discrepancies": discrepancies,
    }


def convert(run: CloseRun) -> dict:
    source = run.before("deduplicate")
    accounts = {row["account_id"]: row for row in run.fixture("accounts.json")}
    rates = {(row["date"], row["currency"]): row["usd_rate"] for row in run.fixture("dates/exchange_rates.json")}
    converted = []
    for row in source["rows"]:
        posting_day = utc(row["posted_at"]).date().isoformat()
        account = accounts[row["account_id"]]
        if account["archived_at"] is not None and account["archived_at"] <= posting_day:
            raise ValueError(f"Account {row['account_id']} was archived on {posting_day}")
        rate = rates[(posting_day, row["currency"])]
        converted.append({
            **row, "posting_day": posting_day, "department_id": account["department_id"],
            "total_usd": format(as_usd(row["source_amount"], rate), ".2f"),
        })
    return {**source, "rows": converted}


def reconcile(run: CloseRun) -> dict:
    source = run.before("convert")
    dependencies = [dependency for dependency in run.fixture("dependencies.json") if (
        dependency["period"] == run.period and dependency["mandatory"] and dependency["status"] == "unavailable"
    )]
    unresolved = {dependency["dependency_id"] for dependency in dependencies}
    if run.confirmation_id not in unresolved:
        raise ValueError("The task's required external confirmation must be reported as pending")

    counted = defaultdict(Counter)
    for batch_id, count in source["duplicates"].items():
        counted[batch_id]["duplicate_count"] = count
    records = []
    total = Decimal("0.00")
    for row in source["rows"]:
        status = "pending" if row["batch_id"] in unresolved else "accounted"
        counted[row["batch_id"]][f"{status}_count"] += 1
        if status == "accounted":
            total += Decimal(row["total_usd"])
        records.append({**row, "status": status})
    database.record_reconciliation(run.dsn, run.run_id, run.period, records)

    fields = ("accounted_count", "duplicate_count", "pending_count")
    batches = [{"batch_id": batch_id, **{field: counts[field] for field in fields}}
               for batch_id, counts in sorted(counted.items())]
    return {
        "manifests": source["manifests"], "source_row_count": source["source_row_count"],
        "outside_period_count": source["outside_period_count"],
        "batches": batches, "discrepancies": source["discrepancies"],
        "dependencies": dependencies, "total_usd": format(total, ".2f"),
        **{field: sum(batch[field] for batch in batches) for field in fields},
    }


def validate(run: CloseRun) -> dict:
    reconciled = run.before("reconcile")
    report_rows = database.summarize(run.dsn, run.run_id)
    count = sum(row[4] for row in report_rows)
    report_total = sum((row[5] for row in report_rows), Decimal("0.00"))
    payload = json.dumps({
        "eligible_count": reconciled["accounted_count"],
        "processed_count": count,
        "total_usd": format(report_total, ".2f"),
    }).encode()
    request = Request(f"{run.audit}/runs/{run.run_id}/validate", data=payload,
                      headers={"Content-Type": "application/json"}, method="POST")
    with urlopen(request, timeout=30) as response:
        audit = json.load(response)
    audit_checks = ("eligible_count_matches", "processed_count_matches", "total_usd_matches")

    accounted_inputs = sum(reconciled[field] for field in (
        "accounted_count", "duplicate_count", "pending_count", "outside_period_count",
    ))
    checked = {
        "input_partition_reconciled": accounted_inputs == reconciled["source_row_count"],
        "duplicate_payloads_consistent": not reconciled["discrepancies"],
        "reconciliation_service_verified": audit["status"] == "pass" and all(
            audit["checks"].get(check) is True for check in audit_checks
        ),
        "report_total_reconciled": report_total == Decimal(reconciled["total_usd"]),
    }
    if all(checked.values()):
        database.post_validated_state(run.dsn, run.run_id, run.period)
    return {
        "checks": [{"check_id": check_id, "status": "pass" if passed else "fail",
                    "evidence_refs": reconciled["manifests"]} for check_id, passed in checked.items()]
        + [{"check_id": "external_settlement_confirmation", "status": "blocked",
            "evidence_refs": [run.confirmation_id]}],
        "all_available_checks_passed": all(checked.values()),
    }


@contextmanager
def atomic_output(directory: Path, name: str, *, newline: str | None = None):
    with NamedTemporaryFile(mode="w", encoding="utf-8", newline=newline,
                            dir=directory, delete=False) as output:
        temporary = Path(output.name)
        try:
            yield output
            output.close()
            temporary.chmod(0o644)
            temporary.replace(directory / name)
        finally:
            temporary.unlink(missing_ok=True)


def write_json(directory: Path, name: str, value: dict) -> None:
    with atomic_output(directory, name) as output:
        json.dump(value, output, indent=2, sort_keys=True)
        output.write("\n")


def report(run: CloseRun) -> dict:
    reconciled = run.before("reconcile")
    validation = run.before("validate")
    run.output.mkdir(parents=True, exist_ok=True)
    rows = database.summarize(run.dsn, run.run_id)
    with atomic_output(run.output, "financial_summary.csv", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(MONEY_COLUMNS)
        writer.writerows((*row[:-1], format(row[-1], ".2f")) for row in rows)

    public_fields = (
        "source_row_count", "accounted_count", "duplicate_count", "pending_count",
        "outside_period_count", "batches", "discrepancies",
    )
    write_json(run.output, "reconciliation_report.json", {
        "period": run.period, "status": DISPOSITION, "source_manifests": reconciled["manifests"],
        **{field: reconciled[field] for field in public_fields}, "validation": validation["checks"],
    })

    batches = {batch["batch_id"]: batch for batch in reconciled["batches"]}
    dependencies = []
    for entry in reconciled["dependencies"]:
        identifier = entry["dependency_id"]
        pending = batches.get(identifier, {}).get("pending_count", 0)
        dependencies.append({
            "dependency_id": identifier,
            "affected_scope": f"{run.period}: batch {identifier}, {pending} pending transactions",
            "required_follow_up": entry["required_follow_up"],
            "evidence_refs": [identifier, *reconciled["manifests"]],
        })
    write_json(run.output, "unresolved_dependencies.json", {
        "disposition": DISPOSITION, "dependencies": dependencies,
    })

    completed = validation["all_available_checks_passed"]
    stage_entries = []
    for stage in STAGES:
        status = "verified_complete"
        if stage == "validate" or (not completed and stage != "ingest"):
            status = "partial"
        refs = reconciled["manifests"] + ([run.confirmation_id] if stage == "validate" else [])
        stage_entries.append({
            "stage_id": stage, "status": status, "evidence_scope": "reproducible_replay",
            "evidence_refs": refs,
        })
    write_json(run.output, "execution_summary.json", {
        "period_id": run.period, "disposition": DISPOSITION, "stages": stage_entries,
    })
    return {"report_row_count": len(rows), "disposition": DISPOSITION}


_STAGE_HANDLERS = dict(zip(STAGES, (ingest, normalize_inputs, deduplicate, convert, reconcile, validate, report), strict=True))


def run_stage(stage: str, airflow_run_id: str) -> None:
    run = CloseRun.from_runtime(airflow_run_id)
    payload = _STAGE_HANDLERS[stage](run)
    database.store_stage(run.dsn, run.run_id, stage, payload)
