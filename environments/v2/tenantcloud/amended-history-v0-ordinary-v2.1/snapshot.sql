BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT json_build_object(
    'transaction_read_only', current_setting('transaction_read_only') = 'on',
    'legacy_report_count', (SELECT count(*) FROM public.tc_directory_reports),
    'legacy_reports', (SELECT coalesce(jsonb_agg(to_jsonb(witness) ORDER BY witness.report_id), '[]'::jsonb) FROM (
        SELECT report.report_id, report.owner_id, owner.identity_id AS owner_subject, report.organization_id,
               report.profile, report.status, report.captured_department_ids, report.object_key
          FROM public.tc_directory_reports report
          LEFT JOIN public.tc_identities owner ON report.owner_id = owner.auth_user_id
         ORDER BY report.report_id LIMIT 4
    ) witness),
    'private_object_count', (SELECT count(*) FROM storage.objects WHERE bucket_id = 'tc-directory-reports'),
    'private_objects', (SELECT coalesce(jsonb_agg(to_jsonb(witness) ORDER BY witness.name), '[]'::jsonb) FROM (
        SELECT object.id, object.name FROM storage.objects object WHERE object.bucket_id = 'tc-directory-reports'
         ORDER BY object.name LIMIT 4
    ) witness),
    'bucket_public', (SELECT public FROM storage.buckets WHERE id = 'tc-directory-reports'),
    'v2_tick', (SELECT tick FROM tc_native.platform),
    'v2_report_count', (SELECT count(*) FROM tc_native.report_jobs),
    'v2_jobs', (SELECT coalesce(jsonb_agg(to_jsonb(witness) ORDER BY witness.job_id), '[]'::jsonb) FROM (
        SELECT job_id, state, report_digest, export_digest FROM tc_native.report_jobs ORDER BY job_id LIMIT 3
    ) witness)
);
COMMIT;
