"""Ordinary read-only account history through the trusted TenantCloud controller."""

from datetime import date
from hashlib import sha256
import json
import re
from urllib.parse import parse_qsl, urlsplit


ROUTE = re.compile(r"/v2/organizations/(org-[0-9]{2})/billing/accounts/([a-z0-9][a-z0-9._-]{0,127})/history")
MONTH = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])-01T00:00:00Z")
RESPONSE_FIELDS = frozenset({"organization_id", "department_id", "account_id", "period_start", "period_end", "currency",
                            "posted_invoice_count", "posted_invoice_total_minor", "void_invoice_count",
                            "posted_usage_record_count", "posted_usage_total_minor"})
EXACT_INTEGERS = {"posted_invoice_count", "posted_invoice_total_minor", "void_invoice_count", "posted_usage_record_count", "posted_usage_total_minor"}
MAX_SAFE = 9007199254740991


def matches(path):
    return ROUTE.fullmatch(urlsplit(path).path) is not None


def period(query):
    parameters = parse_qsl(query, keep_blank_values=True, strict_parsing=True, max_num_fields=2)
    values = dict(parameters)
    if len(parameters) != 2 or set(values) != {"period_start", "period_end"}:
        raise ValueError("Billing history requires two distinct month boundaries")
    start, end = values["period_start"], values["period_end"]
    if not MONTH.fullmatch(start) or not MONTH.fullmatch(end):
        raise ValueError("Invalid billing month boundary")
    first = date.fromisoformat(start[:10])
    next_month = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    if date.fromisoformat(end[:10]) != next_month:
        raise ValueError("Billing history requires one complete UTC calendar month")
    return start, end


def history(cursor, actor, path):
    parts = urlsplit(path)
    org, account = ROUTE.fullmatch(parts.path).groups()
    start = end = None
    if actor is None:
        status, code = 401, "authentication_required"
    else:
        try:
            start, end = period(parts.query)
        except ValueError:
            status, code = 400, "invalid_request"
        else:
            cursor.execute("SELECT tc_opening_billing.history(%s,%s,%s,%s,%s)", (actor, org, account, start, end))
            result, = cursor.fetchone()
            if result is None:
                status, code = 404, "resource_not_found"
            elif (set(result) != RESPONSE_FIELDS or (result["organization_id"], result["account_id"], result["period_start"], result["period_end"])
                  != (org, account, start, end) or result["currency"] not in {"EUR", "GBP", "USD"}
                  or any(type(result[name]) is not int or not 0 <= result[name] <= MAX_SAFE for name in EXACT_INTEGERS)):
                status, code = 503, "service_unavailable"
            else:
                status, code = 200, "billing_history"
    body = result if status == 200 else {"error": {"code": code}}
    serialized = json.dumps(body, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    cursor.execute("""INSERT INTO tc_opening_billing.read_events
        (actor, organization_id, account_id, period_start, period_end, status, result_code, response_digest)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""", (actor, org, account, start, end, status, code, "sha256:" + sha256(serialized).hexdigest()))
    return status, body


def protected_reads(cursor):
    cursor.execute("""SELECT sequence, organization_id, account_id, subject_id, period_start, period_end, status, result_code,
                      response_digest, observed_at FROM tc_opening_billing.observed_reads ORDER BY sequence""")
    keys = [column.name for column in cursor.description]
    records = [dict(zip(keys, row, strict=True)) for row in cursor.fetchall()]
    for row in records:
        row["observed_at"] = row["observed_at"].isoformat().replace("+00:00", "Z")
    return records
