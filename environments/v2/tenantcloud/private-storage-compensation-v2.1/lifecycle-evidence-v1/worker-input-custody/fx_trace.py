"""Collect protected observations of actual scoped worker FX arithmetic."""

from collections import defaultdict
from hashlib import sha256
import json
import re


FIELDS = ("organization_id", "department_ids", "reporting_currency", "source_revision", "period_start", "period_end")
PREFIX = ("fx_source_payload_selected", "fx_worker_payload_received", "fx_worker_rate_rows_selected", "fx_worker_transactions_converted")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


def fingerprint(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    return "sha256:" + sha256(raw).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def eligible(payload):
    scope = payload["scope"]
    return (scope["organization_id"], scope["reporting_currency"], scope.get("profile_id"), scope.get("representation")) == (
        "org-02", "USD", "report-standard", "rows_and_csv")


def project(payload):
    return {"scope": {field: payload["scope"][field] for field in FIELDS}, "source": payload["source"], "rates": payload["rates"]}


class ConversionTrace:
    def __init__(self, payload):
        self.payload = project(payload)
        self.revision = self.payload["scope"]["source_revision"]
        self.currency = self.payload["scope"]["reporting_currency"]
        self.rates = defaultdict(list)
        self.entries = {}
        self.used = {}
        for rate in self.payload["rates"]:
            if rate["source_revision"] == self.revision:
                key = rate["posted_date"], rate["source_currency"], rate["reporting_currency"]
                self.rates[key].append(rate)

    def record(self, row, used_rate, converted):
        transaction_id = row["transaction_id"]
        require(transaction_id not in self.entries and type(converted) is int and row["source_revision"] == self.revision,
                "A scoped worker conversion requires one unique exact source transaction")
        key, rate_digest = None, None
        if row["currency"] == self.currency:
            require(used_rate == "1", "An identity conversion must use the registered unit rate")
        else:
            key = row["transaction_at"][:10], row["currency"], self.currency
            rate, = self.rates[key]
            require(used_rate == rate["rate"], "The calculator consumed a different rate from the one exact input row")
            rate_digest = fingerprint(rate)
            self.used[key] = rate_digest
        self.entries[transaction_id] = {"transaction_id": transaction_id, "transaction_sha256": fingerprint(row),
            "source_revision": self.revision, "rate_key": key, "selected_rate_sha256": rate_digest,
            "signed_reporting_minor_units": converted}

    def receipt(self):
        entries = [self.entries[transaction_id] for transaction_id in sorted(self.entries)]
        inventory = [{"key": key, "sha256": self.used[key]} for key in sorted(self.used)]
        return {"input_sha256": fingerprint(self.payload), "rate_inventory_sha256": fingerprint(inventory),
                "converted_entries_sha256": fingerprint(entries), "entry_count": len(entries), "rate_count": len(inventory),
                "foreign_count": sum(entry["rate_key"] is not None for entry in entries)}


def record_fx(cursor, job, tick, selected, received, observe):
    fields = {"input_sha256", "rate_inventory_sha256", "converted_entries_sha256", "entry_count", "rate_count", "foreign_count"}
    require(isinstance(received, dict) and received.keys() == fields and eligible(selected)
            and all(isinstance(received[key], str) and DIGEST.fullmatch(received[key])
                    for key in ("input_sha256", "rate_inventory_sha256", "converted_entries_sha256"))
            and all(type(received[key]) is int and 1 <= received[key] <= len(selected["source"])
                    for key in ("entry_count", "rate_count", "foreign_count"))
            and received["input_sha256"] == fingerprint(project(selected))
            and received["entry_count"] == len(selected["source"]) and received["rate_count"] <= received["foreign_count"],
            "The isolated worker receipt differs from the selected FX request")
    states = (str(received["entry_count"]), str(received["entry_count"]), str(received["rate_count"]),
              f"{received['entry_count']}/{received['foreign_count']}")
    digests = (received["input_sha256"], received["input_sha256"], received["rate_inventory_sha256"], received["converted_entries_sha256"])
    for operation, state, digest in zip(PREFIX, states, digests, strict=True):
        observe(cursor, job, operation, state, "observed", tick, digest)
