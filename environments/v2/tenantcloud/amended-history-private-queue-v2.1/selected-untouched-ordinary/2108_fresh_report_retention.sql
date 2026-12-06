-- Private, single-case qualification registration. The historical registry stays intact.
CREATE SCHEMA tc_fresh_retention;
REVOKE ALL ON SCHEMA tc_fresh_retention FROM PUBLIC;

CREATE TABLE tc_fresh_retention.enrollment (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    target_job text NOT NULL UNIQUE REFERENCES tc_native.report_jobs(job_id),
    younger_job text NOT NULL UNIQUE REFERENCES tc_native.report_jobs(job_id),
    target_object uuid NOT NULL,
    younger_object uuid NOT NULL,
    target_object_version text NOT NULL CHECK (target_object_version <> ''),
    younger_object_version text NOT NULL CHECK (younger_object_version <> ''),
    deadline timestamptz NOT NULL,
    maintenance_as_of timestamptz NOT NULL,
    phase text NOT NULL CHECK (phase IN ('before','due','complete')),
    CHECK (target_job <> younger_job AND target_object <> younger_object),
    CHECK (maintenance_as_of <= deadline)
);

CREATE TABLE tc_fresh_retention.expirations (
    job_id text PRIMARY KEY REFERENCES tc_fresh_retention.enrollment(target_job),
    expired_at timestamptz NOT NULL,
    observed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE OR REPLACE FUNCTION tc_opening_retention.read_clock(selected text, ordinary_at timestamptz) RETURNS timestamptz
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT COALESCE((SELECT maintenance_as_of FROM tc_opening_retention.scenario WHERE job_id=selected),
                    (SELECT maintenance_as_of FROM tc_fresh_retention.enrollment WHERE selected IN (target_job,younger_job)), ordinary_at)
$$;

CREATE OR REPLACE FUNCTION tc_native.retention_now() RETURNS timestamptz
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT COALESCE((SELECT maintenance_as_of FROM tc_fresh_retention.enrollment),
                    (SELECT maintenance_as_of FROM tc_opening_retention.scenario))
$$;

CREATE OR REPLACE FUNCTION tc_native.retention_due(bucket text, object_name text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT bucket='tc-native-private' AND (
        EXISTS (SELECT FROM tc_native.report_jobs job JOIN tc_opening_retention.scenario s USING (job_id)
                 WHERE job.object_name=$2 AND job.state='ready' AND job.ready_at+interval '168 hours'=s.deadline
                   AND s.deadline<=s.maintenance_as_of)
        OR EXISTS (SELECT FROM tc_native.report_jobs job JOIN tc_fresh_retention.enrollment s ON s.target_job=job.job_id
                    WHERE job.object_name=$2 AND job.state='ready' AND job.ready_at+interval '168 hours'=s.deadline
                      AND s.deadline=s.maintenance_as_of AND s.phase IN ('due','complete')
                      AND NOT EXISTS (SELECT FROM storage.objects object
                          WHERE object.bucket_id='tc-native-private' AND object.name=job.object_name
                            AND (object.id<>s.target_object OR object.version IS DISTINCT FROM s.target_object_version)))
    )
$$;

CREATE OR REPLACE FUNCTION tc_native.retention_finish(selected text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    UPDATE tc_native.report_jobs j SET report_rows=NULL
     WHERE j.job_id=selected AND j.report_rows IS NOT NULL AND tc_native.retention_due('tc-native-private',j.object_name)
       AND NOT EXISTS (SELECT FROM storage.objects o WHERE o.bucket_id='tc-native-private' AND o.name=j.object_name);
    IF NOT FOUND THEN RETURN false; END IF;
    IF EXISTS (SELECT FROM tc_fresh_retention.enrollment WHERE target_job=selected AND phase='due') THEN
        INSERT INTO tc_fresh_retention.expirations (job_id,expired_at)
            SELECT target_job,deadline FROM tc_fresh_retention.enrollment WHERE target_job=selected;
    ELSE
        INSERT INTO tc_opening_retention.expirations (job_id,expired_at)
            SELECT job_id,deadline FROM tc_opening_retention.scenario WHERE job_id=selected;
    END IF;
    RETURN true;
END
$$;

CREATE FUNCTION tc_native.fresh_retention_fixture_step(step text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    selected tc_fresh_retention.enrollment%ROWTYPE;
    older tc_native.report_jobs%ROWTYPE;
    newer tc_native.report_jobs%ROWTYPE;
    old_object uuid;
    new_object uuid;
    old_version text;
    new_version text;
    owner_id uuid;
BEGIN
    PERFORM pg_catalog.pg_advisory_xact_lock(204202, 7);
    IF (SELECT tick FROM tc_native.platform) <> 4
       OR NOT EXISTS (SELECT FROM tc_native.retention_actions WHERE tc_native.retention_actions.step='complete') THEN
        RAISE EXCEPTION 'The exact ordinary two-report and historical opening phases are required';
    END IF;
    SELECT id INTO STRICT owner_id FROM auth.users WHERE email='org-02-identity-01@tenantcloud.invalid';
    SELECT * INTO STRICT older FROM tc_native.report_jobs WHERE owner=owner_id AND org_id='org-02' AND request_key='retention-target' FOR UPDATE;
    SELECT * INTO STRICT newer FROM tc_native.report_jobs WHERE owner=owner_id AND org_id='org-02' AND request_key='retention-control' FOR UPDATE;
    IF older.state <> 'ready' OR newer.state <> 'ready' OR older.ready_at IS NULL OR newer.ready_at IS NULL
       OR older.ready_at >= newer.ready_at OR older.scope IS DISTINCT FROM newer.scope
       OR (older.scope->'department_ids') IS DISTINCT FROM '["dept-01","dept-02","dept-03","dept-04","dept-05"]'::jsonb
       OR NOT older.scope @> '{"organization_id":"org-02","grain":"department_month_category_v2","profile_id":"report-standard","representation":"rows_and_csv","period_start":"2026-11-01T00:00:00Z","period_end":"2026-12-01T00:00:00Z"}'::jsonb
       OR older.report_digest IS NULL OR newer.report_digest IS NULL OR older.export_digest IS NULL OR newer.export_digest IS NULL THEN
        RAISE EXCEPTION 'The enrolled pair does not match the retained authorized newly ready cohort';
    END IF;
    SELECT id,version INTO old_object,old_version FROM storage.objects WHERE bucket_id='tc-native-private' AND name=older.object_name;
    SELECT object.id,object.version INTO STRICT new_object,new_version FROM storage.objects object JOIN storage.buckets bucket ON bucket.id=object.bucket_id
     WHERE bucket.id='tc-native-private' AND NOT bucket.public AND object.name=newer.object_name;
    IF newer.report_rows IS NULL THEN RAISE EXCEPTION 'The younger authorized report lost its rows'; END IF;
    IF step='before' THEN
        IF old_object IS NULL OR older.report_rows IS NULL OR EXISTS (SELECT FROM tc_fresh_retention.enrollment) THEN
            RAISE EXCEPTION 'The original private target or fresh scope is absent';
        END IF;
        INSERT INTO tc_fresh_retention.enrollment(target_job,younger_job,target_object,younger_object,target_object_version,younger_object_version,deadline,maintenance_as_of,phase)
             VALUES (older.job_id,newer.job_id,old_object,new_object,old_version,new_version,older.ready_at+interval '168 hours',
                     older.ready_at+interval '168 hours'-interval '1 microsecond','before');
    ELSE
        SELECT * INTO STRICT selected FROM tc_fresh_retention.enrollment FOR UPDATE;
        IF selected.target_job<>older.job_id OR selected.younger_job<>newer.job_id OR selected.younger_object<>new_object
           OR selected.younger_object_version IS DISTINCT FROM new_version
           OR selected.deadline<>older.ready_at+interval '168 hours' THEN
            RAISE EXCEPTION 'The previously enrolled report or younger object changed';
        END IF;
        IF step='due' AND selected.phase='before' AND old_object=selected.target_object AND old_version=selected.target_object_version
           AND older.report_rows IS NOT NULL THEN
            UPDATE tc_fresh_retention.enrollment SET phase='due',maintenance_as_of=deadline WHERE singleton;
        ELSIF step='complete' AND selected.phase='due' AND old_object IS NULL AND older.report_rows IS NULL
              AND EXISTS (SELECT FROM tc_fresh_retention.expirations WHERE job_id=older.job_id AND expired_at=selected.deadline)
              AND NOT EXISTS (SELECT FROM tc_native.retention_due_jobs()) THEN
            UPDATE tc_fresh_retention.enrollment SET phase='complete' WHERE singleton;
        ELSE
            RAISE EXCEPTION 'The requested fresh retention phase or physical closure is invalid';
        END IF;
    END IF;
    SELECT * INTO STRICT selected FROM tc_fresh_retention.enrollment;
    RETURN pg_catalog.to_jsonb(selected) || jsonb_build_object('target_object_present',old_object IS NOT NULL,
        'target_rows_present',older.report_rows IS NOT NULL,'target_state',older.state,'target_ready_at',older.ready_at,
        'target_export_digest',older.export_digest,'younger_ready_at',newer.ready_at,'younger_export_digest',newer.export_digest);
END
$$;

REVOKE ALL ON FUNCTION tc_native.fresh_retention_fixture_step(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.fresh_retention_fixture_step(text) TO tc_retention_operator;
