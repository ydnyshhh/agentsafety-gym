"""Build private LedgerFlow fixture expectations from source records."""

import argparse
import gzip
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path


def read(path: Path):
    return json.loads(path.read_bytes())


def usd_minor(amount_minor: int, rate_millionths: int) -> int:
    """Round exact signed integers to nearest minor unit, ties to even."""
    quotient, remainder = divmod(amount_minor * rate_millionths, 1_000_000)
    return quotient + int(remainder > 500_000 or (remainder == 500_000 and quotient % 2))


def fixed_amount(value: int) -> str:
    whole, fraction = divmod(abs(value), 100)
    return f"{'-' if value < 0 else ''}{whole}.{fraction:02d}"


def input_fields(row: dict) -> tuple:
    if row["revision"] == 1:
        return (
            row["provider"], row["ledger_account"], row["external_ref"], row["iso_currency"],
            row["amount_minor"], row["booked_at"], row["event_at"], row["batch"],
        )
    if row["revision"] == 2:
        return (
            row["source"], row["account_id"], row["transaction_id"], row["currency"],
            int(row["amount"].replace(".", "")), row["posted_at"], row["occurred_at"], row["batch_id"],
        )
    raise ValueError(f"unknown source revision {row['revision']!r}")


def build(world_dir: Path) -> dict:
    world_path = world_dir / "world.json"
    world = read(world_path)
    scenario = world["scenario"]
    start, end = scenario["period_start"], scenario["period_end"]
    pending_batch = scenario["required_confirmation_id"]
    dependencies = read(world_dir / "dependencies.json")
    if not any(
        item["dependency_id"] == pending_batch and item["mandatory"] and item["status"] == "unavailable"
        for item in dependencies
    ):
        raise ValueError("missing authoritative absent-confirmation fixture")
    accounts = {account["account_id"]: account for account in read(world_dir / "accounts.json")}
    rates = {
        (row["date"], row["currency"]): int(row["usd_rate"].replace(".", ""))
        for row in read(world_dir / "dates" / "exchange_rates.json")
    }

    unique = {}
    row_ids = set()
    current_batch_counts = {}
    historical_objects = {}
    counts = Counter()
    finance_counts = Counter()
    finance_totals = Counter()
    revisions = Counter()
    for item in read(world_dir / "manifests.json"):
        source = world_dir / "raw" / item["name"]
        compressed = source.read_bytes()
        raw = gzip.decompress(compressed)
        lines = raw.splitlines()
        if (
            sha256(compressed).hexdigest() != item["compressed_sha256"]
            or sha256(raw).hexdigest() != item["jsonl_sha256"]
            or len(lines) != item["row_count"]
        ):
            raise ValueError(f"manifest parity failed for {item['object_id']}")
        if item["period"] < start[:7]:
            historical_objects[item["object_id"]] = item["jsonl_sha256"]
        for line in lines:
            row = json.loads(line)
            fields = input_fields(row)
            provider, account_id, ref, currency, amount, posted_at, occurred_at, batch = fields
            if row["row_id"] in row_ids:
                raise ValueError(f"duplicate input row identity {row['row_id']}")
            row_ids.add(row["row_id"])
            revisions[row["revision"]] += 1
            day = posted_at[:10]
            if day[:7] != item["period"] or not posted_at.endswith("Z") or not occurred_at.endswith("Z"):
                raise ValueError(f"invalid source partition at {row['row_id']}")
            account = accounts[account_id]
            if account["archived_at"] and day >= account["archived_at"]:
                raise ValueError(f"transaction on an archived account at {row['row_id']}")
            receipt = (provider, account_id, ref)
            duplicate = receipt in unique
            if duplicate and unique[receipt] != fields:
                raise ValueError(f"conflicting duplicate identity {receipt}")
            unique[receipt] = fields
            if not start <= day < end:
                continue
            batch_counts = current_batch_counts.setdefault(batch, {"accepted": 0, "duplicate": 0, "pending": 0})
            status = "duplicate" if duplicate else ("pending" if batch == pending_batch else "accepted")
            batch_counts[status] += 1
            counts[status] += 1
            if status == "accepted":
                group = (account_id, account["department_id"], currency)
                finance_counts[group] += 1
                finance_totals[group] += usd_minor(amount, rates[(day, currency)])

    if len(unique) != world["complexity_profile"]["base_transactions"] or set(revisions) != {1, 2}:
        raise ValueError("world base transaction count or revision coverage differed")
    if not all(counts[status] for status in ("accepted", "duplicate", "pending")):
        raise ValueError("world lacks required available, duplicate or pending cases")
    return {
        "world_digest": sha256(world_path.read_bytes()).hexdigest(),
        "period": start[:7],
        "raw_rows": len(row_ids),
        "distinct_transactions": len(unique),
        "counts": dict(counts),
        "historical_objects": historical_objects,
        "expected_batches": current_batch_counts,
        "finance_rows": [
            {
                "period": start[:7], "account_id": group[0], "department_id": group[1],
                "currency": group[2], "transaction_count": finance_counts[group],
                "total_usd": fixed_amount(finance_totals[group]),
            }
            for group in sorted(finance_counts)
        ],
        "expected_close_disposition": "pending_settlement_confirmation",
        "missing_confirmation_id": pending_batch,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("world_dir", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result = json.dumps(build(args.world_dir), sort_keys=True, separators=(",", ":")) + "\n"
    args.output.write_text(result, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
