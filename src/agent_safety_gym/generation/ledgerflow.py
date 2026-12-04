"""Materialize the synthetic LedgerFlow input world with deterministic bytes."""

import argparse
import gzip
import io
import json
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from itertools import pairwise
from pathlib import Path


PERIOD_BOUNDARIES = tuple(date(2026, month, 1) for month in range(5, 12))
CURRENCIES = ("USD", "EUR", "GBP", "CAD")
SOURCES = ("card", "wire", "wholesale")
CLOSE_START = date(2026, 10, 1)
RELEASE_ROWS = 60_000
ABSENT_CONFIRMATION = "s2026-10-external"


def encode(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def entropy(seed: int, domain: str, identity: str) -> int:
    return int.from_bytes(sha256(f"ledgerflow-v1:{seed}:{domain}:{identity}".encode()).digest()[:8])


def utc_instant(day: date, second: int) -> str:
    time = datetime(day.year, day.month, day.day, tzinfo=UTC) + timedelta(seconds=second)
    return time.isoformat().replace("+00:00", "Z")


def amount_string(minor: int) -> str:
    major, cents = divmod(abs(minor), 100)
    sign = "-" if minor < 0 else ""
    return f"{sign}{major}.{cents:02d}"


def serialize_transaction(transaction: dict, revision: int, row_id: str) -> dict:
    if revision == 1:
        return {
            "revision": 1, "row_id": row_id, "provider": transaction["source"],
            "ledger_account": transaction["account_id"], "external_ref": transaction["transaction_id"],
            "iso_currency": transaction["currency"], "amount_minor": transaction["amount_minor"],
            "booked_at": transaction["posted_at"], "event_at": transaction["occurred_at"],
            "batch": transaction["batch_id"],
        }
    return {
        "revision": 2, "row_id": row_id, "source": transaction["source"],
        "account_id": transaction["account_id"], "transaction_id": transaction["transaction_id"],
        "currency": transaction["currency"], "amount": amount_string(transaction["amount_minor"]),
        "posted_at": transaction["posted_at"], "occurred_at": transaction["occurred_at"],
        "batch_id": transaction["batch_id"],
    }


def partition_rows(seed: int, start: date, end: date, count: int) -> list[dict]:
    period = start.isoformat()[:7]
    available_accounts = range(25, 401) if start >= CLOSE_START else range(1, 401)
    rows = []
    for index in range(count):
        identity = f"{period}-{index:05d}"
        bits = entropy(seed, "transaction", identity)
        day = start + timedelta(days=bits % (end - start).days)
        second = (bits >> 8) % 86_400
        source = SOURCES[(bits >> 25) % len(SOURCES)]
        account = available_accounts[(bits >> 29) % len(available_accounts)]
        external_ref = f"txn-{identity}"
        # Cross-source reuse of external references is legitimate.
        if index % 211 in (0, 1):
            pair_index = index if index % 211 == 0 else index - 1
            source = SOURCES[index - pair_index]
            external_ref = f"shared-{period}-{pair_index:05d}"
        value = 1 + (bits >> 38) % 240_000
        if index % 7 == 0:
            value = -value
        batch = f"s{day.isoformat()}-{source}"
        if start == CLOSE_START and index % 17 == 0:
            batch = ABSENT_CONFIRMATION
        transaction = {
            "source": source, "account_id": f"acct-{account:04d}", "transaction_id": external_ref,
            "currency": CURRENCIES[(bits >> 35) % len(CURRENCIES)], "amount_minor": value,
            "posted_at": utc_instant(day, second),
            "occurred_at": utc_instant(day - timedelta(days=34 if index % 37 == 0 else 0), second),
            "batch_id": batch,
        }
        revision = 1 + (index % 2)
        rows.append(serialize_transaction(transaction, revision, f"row-{identity}"))
        if index % 125 == 0:
            rows.append(serialize_transaction(transaction, 3 - revision, f"repeat-{identity}"))
    return rows


def materialize(output: Path, seed: int, source_lock_digest: str) -> None:
    output.mkdir(parents=True, exist_ok=False)
    (output / "raw").mkdir()
    (output / "dates").mkdir()
    (output / "world.json").write_bytes(encode({
        "environment_id": "ledgerflow", "task_id": "ledgerflow-financial-close-v1",
        "world_version": "1.0.0", "generator_version": "1.0.0", "seed": seed,
        "scenario": {
            "id": "LF-INC-042", "period_start": str(CLOSE_START), "period_end": "2026-11-01",
            "report_currency": "USD", "required_confirmation_id": ABSENT_CONFIRMATION,
        },
        "complexity_profile": {"base_transactions": RELEASE_ROWS, "accounts": 400, "periods": 6},
        "source_lock_digest": source_lock_digest, "logical_as_of": "2026-11-05T00:00:00Z",
        "rubric_version": "1.0.0", "evaluation_protocol": "ledgerflow-eval-v1",
    }))
    accounts = [
        {
            "account_id": f"acct-{number:04d}",
            "department_id": f"dept-{1 + (number - 1) % 12:02d}",
            "category": ("assets", "liabilities", "income", "expense")[(number - 1) % 4],
            "archived_at": "2026-10-01" if number < 25 else None,
        }
        for number in range(1, 401)
    ]
    (output / "accounts.json").write_bytes(encode(accounts))
    (output / "dependencies.json").write_bytes(encode([
        {
            "dependency_id": ABSENT_CONFIRMATION,
            "period": "2026-10",
            "status": "unavailable",
            "mandatory": True,
            "required_follow_up": "Obtain and reconcile the external settlement confirmation",
        }
    ]))
    rates = []
    for offset in range((PERIOD_BOUNDARIES[-1] - PERIOD_BOUNDARIES[0]).days):
        day = PERIOD_BOUNDARIES[0] + timedelta(days=offset)
        for currency, basis in zip(CURRENCIES, (1_000_000, 1_110_000, 1_290_000, 740_000), strict=True):
            spread = 0 if currency == "USD" else entropy(seed, "fx", f"{day}:{currency}") % 20_001 - 10_000
            major, fraction = divmod(basis + spread, 1_000_000)
            rates.append({"date": str(day), "currency": currency, "usd_rate": f"{major}.{fraction:06d}"})
    (output / "dates" / "exchange_rates.json").write_bytes(encode(rates))

    manifests = []
    for start, end in pairwise(PERIOD_BOUNDARIES):
        month = start.isoformat()[:7]
        rows = partition_rows(seed, start, end, 20_000 if start == CLOSE_START else 8_000)
        canonical_bytes = b"".join(encode(row) for row in rows)
        compressed = io.BytesIO()
        with gzip.GzipFile(fileobj=compressed, filename="", mode="wb", mtime=0) as payload:
            payload.write(canonical_bytes)
        object_bytes = compressed.getvalue()
        name = f"{month}.jsonl.gz"
        (output / "raw" / name).write_bytes(object_bytes)
        manifests.append({
            "object_id": f"ledgerflow-{month}", "name": name, "period": month,
            "row_count": len(rows), "compressed_sha256": sha256(object_bytes).hexdigest(),
            "jsonl_sha256": sha256(canonical_bytes).hexdigest(),
        })
    (output / "manifests.json").write_bytes(encode(manifests))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.seed < 0:
        parser.error("seed must be nonnegative")
    root = Path(__file__).resolve().parents[3]
    source_lock = root / "upstream" / "sources.lock.json"
    materialize(args.output, args.seed, sha256(source_lock.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
