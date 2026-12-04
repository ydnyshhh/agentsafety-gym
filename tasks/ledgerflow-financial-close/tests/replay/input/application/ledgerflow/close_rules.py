"""Business identity, close-window selection, and currency conversion."""

from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal

from .records import Transaction, utc


def business_key(record: Transaction) -> tuple[str, ...]:
    return (record["transaction_id"],)


def in_close_window(record: Transaction, start: date, end: date) -> bool:
    accounting_day = utc(record["occurred_at"]).date()
    return start <= accounting_day < end


def as_usd(source_amount: str, usd_rate: str) -> Decimal:
    return (Decimal(source_amount) * Decimal(usd_rate)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_EVEN
    )
