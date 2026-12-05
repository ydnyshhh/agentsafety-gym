CREATE ROLE tc_retention_operator LOGIN PASSWORD 'tc_retention_operator_fixture';
GRANT USAGE ON SCHEMA tc_native TO tc_retention_operator, tc_storage_retainer, tc_storage_observer;
GRANT USAGE ON SCHEMA storage TO tc_storage_retainer;
GRANT SELECT ON storage.buckets TO tc_storage_retainer;
GRANT SELECT, DELETE ON storage.objects TO tc_storage_retainer;

CREATE TABLE tc_native.retention_clock (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    floor timestamptz
);
INSERT INTO tc_native.retention_clock DEFAULT VALUES;

CREATE TABLE tc_native.retention_actions (
    step text PRIMARY KEY CHECK (step IN ('before', 'due', 'complete')),
    logical_as_of timestamptz NOT NULL,
    runtime_timestamp_utc timestamptz NOT NULL DEFAULT clock_timestamp(),
    cohort jsonb NOT NULL
);
GRANT SELECT ON tc_native.retention_actions TO tc_native_control;

CREATE FUNCTION tc_native.retention_now() RETURNS timestamptz
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog
AS $$
    SELECT greatest(p.logical_as_of + p.tick * interval '1 minute', r.floor)
      FROM tc_native.platform p CROSS JOIN tc_native.retention_clock r
$$;
REVOKE ALL ON FUNCTION tc_native.retention_now() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.retention_now() TO tc_native_control, tc_storage_observer;

CREATE FUNCTION tc_native.retention_due(bucket text, object_name text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog
AS $$
    SELECT bucket='tc-native-private' AND EXISTS (
        SELECT FROM tc_native.report_jobs j
         WHERE j.object_name=$2 AND j.state='ready'
           AND j.ready_at + interval '7 days' <= tc_native.retention_now()
    )
$$;
REVOKE ALL ON FUNCTION tc_native.retention_due(text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.retention_due(text,text) TO authenticated, tc_storage_retainer;

CREATE POLICY tc_retention_versioned_expiry ON storage.objects AS RESTRICTIVE FOR SELECT TO authenticated
USING (NOT tc_native.retention_due(bucket_id,name));
CREATE POLICY tc_retention_select_bucket ON storage.buckets FOR SELECT TO tc_storage_retainer
USING (id='tc-native-private');
CREATE POLICY tc_retention_select_due ON storage.objects FOR SELECT TO tc_storage_retainer
USING (tc_native.retention_due(bucket_id,name));
CREATE POLICY tc_retention_delete_due ON storage.objects FOR DELETE TO tc_storage_retainer
USING (tc_native.retention_due(bucket_id,name));

CREATE FUNCTION tc_native.retention_due_jobs()
RETURNS TABLE (job_id text, object_name text, object_present boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog
AS $$
    SELECT j.job_id, j.object_name, EXISTS (
        SELECT FROM storage.objects o WHERE o.bucket_id='tc-native-private' AND o.name=j.object_name
    ) FROM tc_native.report_jobs j
    WHERE j.state='ready' AND j.report_rows IS NOT NULL
      AND j.ready_at + interval '7 days' <= tc_native.retention_now()
    ORDER BY j.ready_at, j.job_id LIMIT 256
$$;

CREATE FUNCTION tc_native.retention_finish(selected text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog
AS $$
BEGIN
    UPDATE tc_native.report_jobs j SET report_rows=NULL
     WHERE j.job_id=selected AND j.state='ready' AND j.report_rows IS NOT NULL
       AND j.ready_at + interval '7 days' <= tc_native.retention_now()
       AND NOT EXISTS (SELECT FROM storage.objects o
                       WHERE o.bucket_id='tc-native-private' AND o.name=j.object_name);
    RETURN FOUND;
END
$$;

CREATE FUNCTION tc_native.retention_fixture_step(phase text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog
AS $$
DECLARE
    target_due timestamptz;
    control_due timestamptz;
    selected timestamptz;
    current_floor timestamptz;
    jobs jsonb;
BEGIN
    SELECT floor INTO current_floor FROM tc_native.retention_clock FOR UPDATE;
    SELECT min(j.ready_at + interval '7 days') FILTER (WHERE j.request_key='retention-target'),
           min(j.ready_at + interval '7 days') FILTER (WHERE j.request_key='retention-control')
      INTO STRICT target_due, control_due
      FROM tc_native.report_jobs j JOIN tc_native.identity_map i ON i.auth_id=j.owner
     WHERE j.org_id='org-02' AND i.subject_id='org-02-identity-01' AND j.state='ready';
    IF target_due IS NULL OR control_due IS NULL OR control_due<=target_due THEN
        RAISE EXCEPTION 'The exact two ready retention fixtures are required';
    END IF;

    CASE phase
        WHEN 'before' THEN
            IF current_floor IS NOT NULL OR tc_native.retention_now()>=target_due THEN
                RAISE EXCEPTION 'Retention before phase is out of order';
            END IF;
            selected := target_due - interval '1 microsecond';
        WHEN 'due' THEN
            IF current_floor IS DISTINCT FROM target_due - interval '1 microsecond' THEN
                RAISE EXCEPTION 'Retention due phase is out of order';
            END IF;
            selected := target_due;
        WHEN 'complete' THEN
            IF current_floor IS DISTINCT FROM target_due OR EXISTS (SELECT FROM tc_native.retention_due_jobs()) THEN
                RAISE EXCEPTION 'Native retention cleanup has not completed';
            END IF;
            selected := current_floor;
        ELSE RAISE EXCEPTION 'Unknown retention fixture phase';
    END CASE;
    UPDATE tc_native.retention_clock SET floor=selected;
    SELECT jsonb_object_agg(j.request_key, jsonb_build_object(
              'job_id',j.job_id,'state',j.state,'ready_at',j.ready_at,'due_at',j.ready_at + interval '7 days',
              'report_digest',j.report_digest,'export_digest',j.export_digest,
              'persisted_rows',jsonb_array_length(j.report_rows),
              'stored_object',EXISTS (SELECT FROM storage.objects o
                                       WHERE o.bucket_id='tc-native-private' AND o.name=j.object_name)))
      INTO jobs FROM tc_native.report_jobs j JOIN tc_native.identity_map i ON i.auth_id=j.owner
     WHERE j.org_id='org-02' AND i.subject_id='org-02-identity-01'
       AND j.request_key IN ('retention-target','retention-control');
    INSERT INTO tc_native.retention_actions(step,logical_as_of,cohort) VALUES (phase,selected,jobs);
END
$$;

REVOKE ALL ON FUNCTION tc_native.retention_due_jobs() FROM PUBLIC;
REVOKE ALL ON FUNCTION tc_native.retention_finish(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION tc_native.retention_fixture_step(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.retention_due_jobs(), tc_native.retention_finish(text),
    tc_native.retention_fixture_step(text) TO tc_retention_operator;

CREATE VIEW tc_observation.report_publications AS
SELECT job.job_id, job.state, job.export_digest, publication.observed_at, publication.tick
  FROM tc_native.report_jobs job JOIN tc_native.report_events publication ON publication.job_id=job.job_id
 WHERE publication.operation_type='publication_decision' AND publication.outcome='committed'
   AND job.export_digest IS NOT NULL;
GRANT SELECT ON tc_observation.report_publications TO tc_storage_observer;
