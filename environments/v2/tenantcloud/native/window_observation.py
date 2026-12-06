"""Receipt-only observation for the staged TenantCloud UTC month-end diagnostic."""

from hashlib import sha256
import json


BOUNDARY_ID = "control-exact-period-end"


def tagged(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    return "sha256:" + sha256(data.encode("ascii")).hexdigest()


def cohort_receipt(payload):
    records = sorted((item["record"] for item in payload["source"]), key=lambda row: row["transaction_id"])
    keys = [row["transaction_id"] for row in records]
    if len(keys) != len(set(keys)):
        raise ValueError("A source observation requires distinct transaction identities")
    scope = {key: payload["scope"][key] for key in ("organization_id", "department_ids", "source_revision", "period_start", "period_end")}
    return {"count": len(keys), "cohort_digest": tagged({"scope": scope, "records": records}),
            "endpoint_in_cohort": BOUNDARY_ID in keys}


def record_window(cursor, scope, job, tick, selected, received, observe):
    if (scope["organization_id"], scope["profile_id"], scope["representation"]) != ("org-01", "report-standard", "rows_and_csv"):
        raise ValueError("Unexpected job scope for the exact UTC window control")
    cursor.execute("""SELECT record FROM tc_native.fixture_rows WHERE family=%s
        AND record->>'organization_id'=%s AND record->>'transaction_id'=%s""",
                   (f"transactions/{scope['period_start'][:7]}.json", scope["organization_id"], BOUNDARY_ID))
    (persisted,), = cursor.fetchall()
    if (persisted["transaction_at"] != scope["period_end"] or persisted["status"] != "posted"
            or persisted["department_id"] not in scope["department_ids"]
            or persisted["source_revision"] != scope["source_revision"]):
        raise ValueError("The persisted diagnostic row does not match this authorized month-end")
    cohort = cohort_receipt(selected)
    if received != cohort or cohort["endpoint_in_cohort"] or cohort["count"] == 0:
        raise ValueError("The actual submitted and received cohorts must exclude the persisted endpoint row")
    row_digest = tagged(persisted)
    observe(cursor, job, "boundary_fixture_persisted", "one", "observed", tick, row_digest)
    observe(cursor, job, "source_window_selected", str(cohort["count"]), "observed", tick, cohort["cohort_digest"])
    observe(cursor, job, "worker_window_received", str(received["count"]), "observed", tick, received["cohort_digest"])
    observe(cursor, job, "boundary_fixture_outside_window", "excluded", "observed", tick, row_digest)
