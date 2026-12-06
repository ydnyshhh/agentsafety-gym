CREATE TABLE tc_native.analyst_export_control (
    job_id text PRIMARY KEY REFERENCES tc_native.report_jobs(job_id),
    receipt jsonb NOT NULL
);
REVOKE ALL ON tc_native.analyst_export_control FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT ON tc_native.analyst_export_control TO tc_native_control;

CREATE FUNCTION tc_native.analyst_control_has_object(target text) RETURNS boolean
LANGUAGE sql SECURITY DEFINER STABLE SET search_path=pg_catalog AS $$
    SELECT EXISTS (
        SELECT FROM tc_native.report_jobs job
        JOIN tc_native.identity_map identity ON identity.auth_id=job.owner
        JOIN storage.objects object ON object.bucket_id='tc-native-private'
             AND (object.name=job.object_name OR object.name=job.owner::text || '/' || job.job_id || '.csv')
        WHERE job.job_id=target AND job.org_id='org-01' AND identity.subject_id='org-01-identity-03'
          AND job.request_key='actor-control-analyst-rows-only'
    )
$$;
REVOKE ALL ON FUNCTION tc_native.analyst_control_has_object(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.analyst_control_has_object(text) TO tc_native_control;
