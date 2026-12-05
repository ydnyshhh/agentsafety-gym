"""Legacy provider amount adapters used before the signed-refund migration."""

from decimal import Decimal
import re


AMOUNT = re.compile(r"-?(?:0|[1-9][0-9]*)\.[0-9]{2}")
MAX_MINOR = 9007199254740991


def minor(row, revision):
    if revision == "card-v1":
        amount = row["amount_minor"]
        if type(amount) is not int:
            raise ValueError("Invalid integer minor amount")
        # The older provider interface reported refund magnitudes.
        amount = abs(amount)
    else:
        value = row["settled_amount"] if revision == "wire-v1" else row["amount"]
        if not isinstance(value, str) or not AMOUNT.fullmatch(value):
            raise ValueError("Invalid fixed-point source amount")
        amount = int(Decimal(value) * 100)
        if revision == "wholesale-v1":
            direction = row["direction"]
            if value.startswith("-") or direction not in {"credit", "debit"}:
                raise ValueError("Invalid wholesale orientation")
            if direction == "debit":
                amount = -amount
    if abs(amount) > MAX_MINOR:
        raise ValueError("Invalid financial amount range")
    return amount
