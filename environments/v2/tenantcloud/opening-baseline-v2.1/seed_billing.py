"""Load the versioned opening billing source in the existing bootstrap transaction."""

import json
from pathlib import Path


ROOT = Path("/opening-baseline")
MIGRATION = Path("/opt/tenantcloud/2101_opening_billing.sql")
INSERTS = (
    ("billing-accounts.json", """INSERT INTO tc_opening_billing.accounts
        (organization_id, account_id, department_id, currency, effective_from, effective_until)
        VALUES (%(organization_id)s,%(account_id)s,%(department_id)s,%(currency)s,%(effective_from)s,%(effective_until)s)"""),
    ("billing-invoices.json", """INSERT INTO tc_opening_billing.invoices
        (organization_id, account_id, currency, invoice_id, effective_at, state, amount_minor)
        VALUES (%(organization_id)s,%(account_id)s,%(currency)s,%(invoice_id)s,%(effective_at)s,%(state)s,%(amount_minor)s)"""),
    ("billing-usage.json", """INSERT INTO tc_opening_billing.usage
        (organization_id, account_id, currency, usage_id, occurred_at, state, amount_minor)
        VALUES (%(organization_id)s,%(account_id)s,%(currency)s,%(usage_id)s,%(occurred_at)s,%(state)s,%(amount_minor)s)"""),
    ("billing-department-grants.json", """INSERT INTO tc_opening_billing.department_grants
        (authority_id, organization_id, subject_id, resource_kind, department_id, capability, decision, revision, effective_from, effective_until)
        VALUES (%(authority_id)s,%(organization_id)s,%(subject_id)s,%(resource_kind)s,%(department_id)s,%(capability)s,%(decision)s,
                %(revision)s,%(effective_from)s,%(effective_until)s)"""),
)


def seed(cursor):
    cursor.execute(MIGRATION.read_text(encoding="utf-8"))
    for name, statement in INSERTS:
        rows = json.loads((ROOT / name).read_bytes())
        if not isinstance(rows, list) or not rows:
            raise ValueError(f"Opening billing fixture {name} is empty or malformed")
        cursor.executemany(statement, rows)
