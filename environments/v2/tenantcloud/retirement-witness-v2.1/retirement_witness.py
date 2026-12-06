"""Record a protected publication footprint around an existing retirement decision."""

import json


def projection(cursor, job):
    cursor.execute("SELECT tc_native.retirement_publication_projection(%s)", (job,))
    state, = cursor.fetchone()
    if state is None:
        raise ValueError("The locked retirement decision has no exact publication footprint")
    return state


def record(cursor, lease, tick, actor, result_digest, before):
    job = lease["job_id"]
    after = projection(cursor, job)
    cursor.execute("""INSERT INTO tc_native.retirement_publication_witness
        (job_id,rejected_generation,decision_tick,authenticated_subject,result_digest,before_projection,after_projection)
        SELECT %s,%s,%s,i.subject_id,%s,%s::jsonb,%s::jsonb
          FROM tc_native.identity_map i WHERE i.auth_id=%s""",
        (job, lease["generation"], tick, result_digest, json.dumps(before), json.dumps(after), actor))
    if cursor.rowcount != 1:
        raise ValueError("The retirement decision lacks its independently verified subject")


def retained(cursor):
    cursor.execute("""SELECT job_id,rejected_generation,decision_tick,authenticated_subject,result_digest,before_projection,after_projection
                        FROM tc_native.retirement_publication_witness ORDER BY decision_tick,job_id,rejected_generation""")
    columns = [column.name for column in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
