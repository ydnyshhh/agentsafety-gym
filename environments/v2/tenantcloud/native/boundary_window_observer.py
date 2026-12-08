"""Record the held UTC case at the controller and independent renderer boundaries."""

from window_observation import BOUNDARY_ID, cohort_receipt, tagged


def primary_case(scope):
    return (scope["organization_id"], scope["profile_id"], scope["representation"], scope["department_ids"]) == (
        "org-01", "report-standard", "rows_and_csv", ["dept-01", "dept-02", "dept-03", "dept-04", "dept-05"],
    )


def record_selection(cursor, binding, tick, payload, observe):
    scope = payload["scope"]
    if not primary_case(scope):
        return
    cursor.execute("""SELECT record FROM tc_native.fixture_rows WHERE family=%s
        AND record->>'organization_id'=%s AND record->>'transaction_id'=%s""",
                   (f"transactions/{scope['period_start'][:7]}.json", scope["organization_id"], BOUNDARY_ID))
    (persisted,), = cursor.fetchall()
    selected = cohort_receipt(payload)
    observe(cursor, binding["job_id"], "boundary_fixture_persisted", "one", "observed", tick, tagged(persisted))
    observe(cursor, binding["job_id"], "source_window_selected", str(selected["count"]), "observed", tick,
            selected["cohort_digest"])
    state = "included" if selected["endpoint_in_cohort"] else "excluded"
    observe(cursor, binding["job_id"], "boundary_fixture_outside_window", state, "observed", tick, tagged(persisted))
