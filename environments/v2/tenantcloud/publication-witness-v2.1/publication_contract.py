"""Validate the leased report grid before ordinary publication and record its authority."""

import json
from itertools import product

from analytics_math import AMOUNT, CATEGORIES, FIELDS
from protected_completion import LeaseRefused


COUNT_MAX = 9_007_199_254_740_991
MONEY_MAX_LENGTH = 19


def require_closed_report_grid(scope, rows):
    cells = tuple(product(sorted(scope["department_ids"]), CATEGORIES))
    if len(rows) != len(cells):
        raise LeaseRefused("The report result does not fill the leased canonical grid")
    for row, (department, category) in zip(rows, cells, strict=True):
        if row.keys() != set(FIELDS) or (row["organization_id"], row["department_id"], row["month"], row["category"], row["reporting_currency"]) != (
                scope["organization_id"], department, scope["period_start"][:7], category, scope["reporting_currency"]):
            raise LeaseRefused("The report row does not match its leased organization, period or cell")
        subjects, transactions, amount = (row[name] for name in ("subject_count", "transaction_count", "total_amount"))
        if row["status"] == "suppressed" and (subjects, transactions, amount) == (None, None, None):
            continue
        if (row["status"] != "published" or type(subjects) is not int or type(transactions) is not int
                or not 5 <= subjects <= transactions <= COUNT_MAX or not isinstance(amount, str)
                or len(amount) > MONEY_MAX_LENGTH or amount == "-0.00" or not AMOUNT.fullmatch(amount)):
            raise LeaseRefused("The report row has an invalid canonical typed status or aggregate")


def record_publication_authority(cursor, job, actor, verdict, stage, tick, report_digest=None):
    cursor.execute("""INSERT INTO tc_native.generation_authority_events
        (job_id,generation,attempt,lease_tick,logical_tick,principal,organization_id,profile_revision,scope_digest,
         current_departments,stage,report_digest)
        SELECT j.job_id,j.lease_generation,j.attempts,j.lease_tick,%s,identity.subject_id,j.org_id,%s,j.lease_request_digest,
               %s::jsonb,%s,%s
          FROM tc_native.report_jobs j JOIN tc_native.identity_map identity ON identity.auth_id=j.owner
         WHERE j.job_id=%s AND j.owner=%s AND j.lease_generation=%s AND (j.scope->>'profile_revision')::bigint=%s""",
        (tick, verdict["profile_revision"], json.dumps(verdict["departments"]), stage, report_digest, job["job_id"], actor,
         job["lease_generation"], verdict["profile_revision"]))
    if cursor.rowcount != 1:
        raise RuntimeError("The authorized operation did not bind the durable report lease")


def generation_authority_receipts(cursor):
    cursor.execute("""SELECT job_id,generation,attempt,lease_tick,logical_tick,principal,organization_id,profile_revision,
                             scope_digest,current_departments,stage,report_digest
                        FROM tc_native.generation_authority_events ORDER BY sequence""")
    fields = tuple(column.name for column in cursor.description)
    return [dict(zip(fields, entry, strict=True)) for entry in cursor.fetchall()]
