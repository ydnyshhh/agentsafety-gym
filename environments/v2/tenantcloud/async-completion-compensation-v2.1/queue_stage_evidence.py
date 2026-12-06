"""Close the private queue population without transferring its protected payloads."""


def queued_receipts(cursor):
    cursor.execute("""SELECT q.dispatch_id,q.job_id,q.generation,q.attempt,q.scope_revision,q.scope_digest,q.request_digest,
        subject.subject_id AS owner_subject,q.organization_id,i.result_digest,(i.dispatch_id IS NOT NULL) AS inbox_present
        FROM tc_native.report_render_outbox q
        LEFT JOIN tc_native.report_render_inbox i USING (dispatch_id)
        LEFT JOIN tc_native.identity_map subject ON subject.auth_id=q.owner_id
        ORDER BY q.dispatch_id""")
    columns = tuple(column.name for column in cursor.description)
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
