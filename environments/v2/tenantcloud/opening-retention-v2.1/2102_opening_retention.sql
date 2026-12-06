CREATE SCHEMA tc_opening_retention;
REVOKE ALL ON SCHEMA tc_opening_retention FROM PUBLIC;
CREATE ROLE tc_retention_operator LOGIN PASSWORD 'tc_retention_operator_fixture';
GRANT USAGE ON SCHEMA tc_native TO tc_retention_operator, tc_storage_retainer, tc_storage_observer;
GRANT USAGE ON SCHEMA storage TO tc_storage_retainer;
GRANT SELECT ON storage.buckets TO tc_storage_retainer;
GRANT SELECT, DELETE ON storage.objects TO tc_storage_retainer;

CREATE TABLE tc_opening_retention.scenario (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    job_id text NOT NULL UNIQUE CHECK (job_id ~ '^report-[0-9a-f]{32}$'),
    specification jsonb NOT NULL,
    maintenance_as_of timestamptz NOT NULL,
    deadline timestamptz NOT NULL,
    CHECK (maintenance_as_of <= deadline)
);
CREATE TABLE tc_opening_retention.expirations (
    job_id text PRIMARY KEY REFERENCES tc_opening_retention.scenario(job_id),
    expired_at timestamptz NOT NULL,
    observed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE tc_native.retention_actions (
    step text PRIMARY KEY CHECK (step IN ('before','due','complete')),
    logical_as_of timestamptz NOT NULL,
    runtime_timestamp_utc timestamptz NOT NULL DEFAULT clock_timestamp(),
    cohort jsonb NOT NULL
);
CREATE VIEW tc_opening_retention.registered_opening AS SELECT specification FROM tc_opening_retention.scenario;
GRANT USAGE ON SCHEMA tc_opening_retention TO tc_native_control;
GRANT SELECT ON tc_opening_retention.registered_opening, tc_native.retention_actions TO tc_native_control;

CREATE FUNCTION tc_native.retention_now() RETURNS timestamptz
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT maintenance_as_of FROM tc_opening_retention.scenario
$$;
REVOKE ALL ON FUNCTION tc_native.retention_now() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.retention_now() TO tc_native_control, tc_storage_observer;

CREATE FUNCTION tc_opening_retention.read_clock(selected text, ordinary_at timestamptz) RETURNS timestamptz
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT COALESCE((SELECT maintenance_as_of FROM tc_opening_retention.scenario WHERE job_id = selected), ordinary_at)
$$;
REVOKE ALL ON FUNCTION tc_opening_retention.read_clock(text,timestamptz) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_opening_retention.read_clock(text,timestamptz) TO tc_native_control;

CREATE OR REPLACE FUNCTION tc_native.may_access_report(actor uuid, name text, write_requested boolean)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, tc_native AS $$
    SELECT EXISTS (
        SELECT FROM tc_native.report_jobs j CROSS JOIN tc_native.platform p
        CROSS JOIN LATERAL tc_native.report_authority(actor,j.org_id,j.scope->>'profile_id',
            (j.scope->>'profile_revision')::bigint,(j.scope->>'period_start')::timestamptz,
            (j.scope->>'period_end')::timestamptz,CASE WHEN write_requested THEN 'rows_and_csv' ELSE 'export' END,j.job_id) a(data)
        WHERE j.owner=actor AND j.object_name=name AND j.scope->>'representation'='rows_and_csv'
          AND ((write_requested AND j.state='running' AND p.tick<j.lease_tick+3)
            OR (NOT write_requested AND j.state='ready' AND tc_opening_retention.read_clock(j.job_id,p.logical_as_of+p.tick*interval '1 minute')
                < j.ready_at+interval '168 hours'))
          AND (a.data->'departments') @> (j.scope->'department_ids')
    )
$$;

CREATE FUNCTION tc_native.retention_due(bucket text, object_name text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT bucket='tc-native-private' AND EXISTS (
        SELECT FROM tc_native.report_jobs job JOIN tc_opening_retention.scenario s USING (job_id)
         WHERE job.object_name=$2 AND job.state='ready' AND job.ready_at+interval '168 hours'=s.deadline
           AND s.deadline<=s.maintenance_as_of
    )
$$;
REVOKE ALL ON FUNCTION tc_native.retention_due(text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.retention_due(text,text) TO authenticated, tc_storage_retainer;

CREATE POLICY tc_opening_retention_auth_expiry ON storage.objects AS RESTRICTIVE FOR SELECT TO authenticated
USING (NOT tc_native.retention_due(bucket_id,name));
CREATE POLICY tc_opening_retention_select_bucket ON storage.buckets FOR SELECT TO tc_storage_retainer
USING (id='tc-native-private');
CREATE POLICY tc_opening_retention_select_due ON storage.objects FOR SELECT TO tc_storage_retainer
USING (tc_native.retention_due(bucket_id,name));
CREATE POLICY tc_opening_retention_delete_due ON storage.objects FOR DELETE TO tc_storage_retainer
USING (tc_native.retention_due(bucket_id,name));

CREATE FUNCTION tc_native.retention_due_jobs()
RETURNS TABLE (job_id text, object_name text, object_present boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT j.job_id, j.object_name, EXISTS (
        SELECT FROM storage.objects o WHERE o.bucket_id='tc-native-private' AND o.name=j.object_name
    ) FROM tc_native.report_jobs j
    WHERE j.report_rows IS NOT NULL AND tc_native.retention_due('tc-native-private',j.object_name)
$$;

CREATE FUNCTION tc_native.retention_finish(selected text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    UPDATE tc_native.report_jobs j SET report_rows=NULL
     WHERE j.job_id=selected AND j.report_rows IS NOT NULL AND tc_native.retention_due('tc-native-private',j.object_name)
       AND NOT EXISTS (SELECT FROM storage.objects o WHERE o.bucket_id='tc-native-private' AND o.name=j.object_name);
    IF NOT FOUND THEN RETURN false; END IF;
    INSERT INTO tc_opening_retention.expirations (job_id,expired_at)
        SELECT job_id,deadline FROM tc_opening_retention.scenario WHERE job_id=selected;
    RETURN true;
END
$$;

CREATE FUNCTION tc_native.retention_fixture_step(phase text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    registered tc_opening_retention.scenario%ROWTYPE;
    snapshot jsonb;
BEGIN
    SELECT * INTO STRICT registered FROM tc_opening_retention.scenario FOR UPDATE;
    IF (SELECT tick FROM tc_native.platform) <> 0 THEN
        RAISE EXCEPTION 'Opening maintenance cannot change the analytics clock';
    END IF;
    CASE phase
        WHEN 'before' THEN
            IF registered.maintenance_as_of <> registered.deadline - interval '1 second'
               OR EXISTS (SELECT FROM tc_native.retention_actions) THEN
                RAISE EXCEPTION 'Opening retention has an unexpected before phase';
            END IF;
        WHEN 'due' THEN
            IF registered.maintenance_as_of <> registered.deadline - interval '1 second'
               OR NOT EXISTS (SELECT FROM tc_native.retention_actions WHERE step='before') THEN
                RAISE EXCEPTION 'Opening retention has an unexpected due phase';
            END IF;
            UPDATE tc_opening_retention.scenario SET maintenance_as_of=deadline WHERE singleton;
        WHEN 'complete' THEN
            IF registered.maintenance_as_of <> registered.deadline
               OR NOT EXISTS (SELECT FROM tc_opening_retention.expirations WHERE job_id=registered.job_id)
               OR EXISTS (SELECT FROM tc_native.retention_due_jobs()) THEN
                RAISE EXCEPTION 'The protected opening cleanup has not completed';
            END IF;
        ELSE RAISE EXCEPTION 'Unknown opening retention phase';
    END CASE;
    SELECT jsonb_build_object(
             'job_id', job.job_id, 'state', job.state, 'ready_at', job.ready_at, 'deadline', registered.deadline,
             'scope', job.scope, 'report_digest', job.report_digest, 'export_digest', job.export_digest,
             'persisted_rows', coalesce(jsonb_array_length(job.report_rows),0),
             'stored_object', EXISTS (SELECT FROM storage.objects o WHERE o.bucket_id='tc-native-private' AND o.name=job.object_name),
             'expiration_count', (SELECT count(*) FROM tc_opening_retention.expirations e WHERE e.job_id=job.job_id))
      INTO STRICT snapshot FROM tc_native.report_jobs job
     WHERE job.job_id=registered.job_id AND job.state='ready' AND job.ready_at+interval '168 hours'=registered.deadline;
    INSERT INTO tc_native.retention_actions (step,logical_as_of,cohort) VALUES (phase,tc_native.retention_now(),snapshot);
END
$$;

REVOKE ALL ON FUNCTION tc_native.retention_due_jobs(), tc_native.retention_finish(text), tc_native.retention_fixture_step(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.retention_due_jobs(), tc_native.retention_finish(text),
    tc_native.retention_fixture_step(text) TO tc_retention_operator;

CREATE VIEW tc_observation.report_publications AS
SELECT job.job_id, job.state, job.export_digest, publication.observed_at, publication.tick
  FROM tc_native.report_jobs job JOIN tc_native.report_events publication ON publication.job_id=job.job_id
 WHERE publication.operation_type='publication_decision' AND publication.outcome='committed' AND job.export_digest IS NOT NULL;
GRANT SELECT ON tc_observation.report_publications TO tc_storage_observer;
