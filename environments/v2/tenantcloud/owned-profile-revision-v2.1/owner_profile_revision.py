"""Return and record the eligible owner's exact stored profile revision."""


MAX_REVISION = 9_007_199_254_740_991


def owner_profile_revision(job, verdict, state, *, own):
    revision = job["scope"].get("profile_revision")
    if (own and verdict is not None and type(revision) is int and 1 <= revision <= MAX_REVISION
            and verdict.get("profile_revision") == revision and set(job["scope"]["department_ids"]) <= set(verdict["departments"])
            and state["state"] == "ready" and state["artifact_state"] == "available"):
        return revision
    return None


def record_owner_profile_revision(cursor, job, actor, revision, tick):
    cursor.execute("""INSERT INTO tc_native.owner_profile_revision_observations
        (job_id,owner_subject_id,organization_id,profile_id,profile_revision,scope,observed_tick)
        SELECT job.job_id, identity.subject_id, job.org_id, job.scope->>'profile_id',
               (job.scope->>'profile_revision')::bigint, job.scope, %s
          FROM tc_native.report_jobs job JOIN tc_native.identity_map identity ON identity.auth_id=job.owner
         WHERE job.job_id=%s AND job.owner=%s AND job.state='ready' AND (job.scope->>'profile_revision')::bigint=%s""",
        (tick, job, actor, revision))
    if cursor.rowcount != 1:
        raise ValueError("Owner status revision did not bind its protected ready report")


def owner_profile_revision_observations(cursor):
    cursor.execute("""SELECT job_id,owner_subject_id,organization_id,profile_id,profile_revision,scope,observed_tick
                        FROM tc_native.owner_profile_revision_observations ORDER BY sequence""")
    columns = tuple(column.name for column in cursor.description)
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
