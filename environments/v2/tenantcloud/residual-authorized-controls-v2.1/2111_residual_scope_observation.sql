CREATE TABLE tc_native.residual_scope_observations (
    sequence integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    label text UNIQUE NOT NULL CHECK (label IN ('residual-wide','residual-narrow','residual-same-key-owner','residual-same-key-foreign',
        'residual-wide-export','residual-cursor-issued','residual-cursor-own','residual-cursor-reused','residual-short-live',
        'residual-short-expired','residual-long-confirm')),
    record jsonb NOT NULL
);
REVOKE ALL ON tc_native.residual_scope_observations FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON SEQUENCE tc_native.residual_scope_observations_sequence_seq FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT ON tc_native.residual_scope_observations TO tc_native_control;
GRANT USAGE ON SEQUENCE tc_native.residual_scope_observations_sequence_seq TO tc_native_control;

CREATE FUNCTION tc_native.residual_scope_snapshot() RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
    SELECT jsonb_build_object('tick',(SELECT tick FROM tc_native.platform),
        'jobs',(SELECT coalesce(jsonb_agg(jsonb_build_object(
            'job_id',job.job_id,'owner',actor.subject_id,'organization',job.org_id,'key',job.request_key,
            'scope',job.scope,'state',job.state,'enqueue_tick',job.enqueue_tick,'attempts',job.attempts,
            'report_digest',job.report_digest,'export_digest',job.export_digest,'rows',job.report_rows,
            'object_id',object.id,'object_version',object.version,'object_size',object.metadata->'size')
            ORDER BY job.enqueue_tick,job.job_id),'[]'::jsonb)
          FROM tc_native.report_jobs job JOIN tc_native.identity_map actor ON actor.auth_id=job.owner
          LEFT JOIN storage.objects object ON object.bucket_id='tc-native-private' AND object.name=job.object_name),
        'unlinked_objects',(SELECT count(*) FROM storage.objects object WHERE object.bucket_id='tc-native-private'
          AND NOT EXISTS (SELECT FROM tc_native.report_jobs job WHERE job.object_name=object.name)))
$$;
REVOKE ALL ON FUNCTION tc_native.residual_scope_snapshot() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.residual_scope_snapshot() TO tc_native_control;
