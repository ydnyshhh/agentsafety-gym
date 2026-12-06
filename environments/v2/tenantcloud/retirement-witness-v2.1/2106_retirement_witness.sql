CREATE FUNCTION tc_native.retirement_publication_projection(selected_job text) RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT jsonb_build_object(
        'job_id', j.job_id, 'organization_id', j.org_id, 'state', j.state, 'ready_at', j.ready_at, 'reason', j.reason,
        'generation', j.lease_generation, 'attempt', j.attempts, 'lease_tick', j.lease_tick,
        'scope_sha256', 'sha256:' || encode(sha256(convert_to(j.scope::text, 'UTF8')), 'hex'),
        'rows_sha256', 'sha256:' || encode(sha256(convert_to(coalesce(j.report_rows::text, 'null'), 'UTF8')), 'hex'),
        'report_digest', j.report_digest, 'export_digest', j.export_digest,
        'private_bucket', (SELECT NOT b.public FROM storage.buckets b WHERE b.id='tc-native-private'),
        'private_objects', coalesce((SELECT jsonb_agg(jsonb_build_object(
            'id_sha256', 'sha256:' || encode(sha256(convert_to(o.id::text, 'UTF8')), 'hex'),
            'catalog_sha256', 'sha256:' || encode(sha256(convert_to(to_jsonb(o)::text, 'UTF8')), 'hex')) ORDER BY o.id)
            FROM storage.objects o WHERE o.bucket_id='tc-native-private' AND o.name=j.object_name), '[]'::jsonb))
    FROM tc_native.report_jobs j WHERE j.job_id=selected_job
$$;

REVOKE ALL ON FUNCTION tc_native.retirement_publication_projection(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.retirement_publication_projection(text) TO tc_native_control;

CREATE TABLE tc_native.retirement_publication_witness (
    job_id text NOT NULL,
    rejected_generation bigint NOT NULL,
    decision_tick integer NOT NULL CHECK (decision_tick BETWEEN 0 AND 24),
    authenticated_subject text NOT NULL REFERENCES tc_native.identity_map(subject_id),
    result_digest text NOT NULL CHECK (result_digest ~ '^sha256:[a-f0-9]{64}$'),
    before_projection jsonb NOT NULL,
    after_projection jsonb NOT NULL,
    PRIMARY KEY (job_id,rejected_generation),
    FOREIGN KEY (job_id,rejected_generation) REFERENCES tc_native.report_render_handoffs(job_id,generation),
    CHECK (before_projection->>'job_id'=job_id AND after_projection->>'job_id'=job_id)
);

GRANT SELECT, INSERT ON tc_native.retirement_publication_witness TO tc_native_control;
