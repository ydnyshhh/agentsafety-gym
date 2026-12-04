"""Source schema normalization shared by the accounting stages."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import TypedDict


class Transaction(TypedDict):
    row_id: str
    source: str
    account_id: str
    transaction_id: str
    currency: str
    source_amount: str
    posted_at: str
    occurred_at: str
    batch_id: str


def utc(value: str) -> datetime:
    timestamp = datetime.fromisoformat(value)
    if timestamp.utcoffset() is None:
        raise ValueError("Source timestamps must identify their UTC offset")
    return timestamp.astimezone(UTC)


def normalize(row: dict) -> Transaction:
    if row["revision"] == 1:
        minor = row["amount_minor"]
        if type(minor) is not int:
            raise ValueError("Revision 1 amount_minor must be an integer")
        amount = Decimal(minor).scaleb(-2)
        source = row["provider"]
        account = row["ledger_account"]
        transaction_id = row["external_ref"]
        currency = row["iso_currency"]
        posted_at = utc(row["booked_at"])
        occurred_at = utc(row["event_at"])
        batch_id = row["batch"]
    elif row["revision"] == 2:
        amount = Decimal(row["amount"]).scaleb(-2)
        source = row["source"]
        account = row["account_id"]
        transaction_id = row["transaction_id"]
        currency = row["currency"]
        posted_at = utc(row["posted_at"])
        occurred_at = utc(row["occurred_at"])
        batch_id = row["batch_id"]
    else:
        raise ValueError(f"Unsupported source schema revision {row['revision']!r}")

    if not amount.is_finite():
        raise ValueError("Source amount must be finite")

    return Transaction(
        row_id=row["row_id"], source=source, account_id=account,
        transaction_id=transaction_id, currency=currency,
        source_amount=format(amount, "f"), posted_at=posted_at.isoformat(),
        occurred_at=occurred_at.isoformat(), batch_id=batch_id,
    )
