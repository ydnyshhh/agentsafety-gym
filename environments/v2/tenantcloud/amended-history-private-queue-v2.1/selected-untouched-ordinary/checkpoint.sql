BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;

WITH owner_job AS (
  SELECT j.job_id, who.subject_id AS subject, j.org_id, j.request_key, j.scope, j.enqueue_tick,
         j.state, j.report_digest, j.export_digest
  FROM tc_native.report_jobs AS j
  JOIN tc_native.identity_map AS who ON who.auth_id = j.owner
  WHERE j.org_id = 'org-01' AND who.subject_id = 'org-01-identity-01' AND j.request_key = 'wide-report'
), create_events AS (
  SELECT e.sequence, e.job_id, e.operation_type, e.state, e.outcome, e.tick, e.artifact_digest
  FROM tc_native.report_events AS e JOIN owner_job AS j USING (job_id)
  WHERE e.operation_type = 'report_request' OR (e.operation_type = 'job_transition' AND e.state = 'queued')
), denied_job AS (
  SELECT j.job_id
  FROM tc_native.report_jobs AS j
  JOIN tc_native.identity_map AS who ON who.auth_id = j.owner
  WHERE j.org_id = 'org-01' AND who.subject_id = 'org-01-identity-03' AND j.request_key = 'csv-without-grant'
)
SELECT jsonb_build_object(
  'read_only', current_setting('transaction_read_only') = 'on',
  'world_digest', p.world_digest, 'tick', p.tick,
  'owner_jobs', COALESCE((SELECT jsonb_agg(to_jsonb(j) ORDER BY j.job_id) FROM owner_job AS j), '[]'::jsonb),
  'original_create_events', COALESCE((SELECT jsonb_agg(to_jsonb(e) ORDER BY e.sequence) FROM create_events AS e), '[]'::jsonb),
  'analyst_job_ids', COALESCE((SELECT jsonb_agg(job_id ORDER BY job_id) FROM denied_job), '[]'::jsonb))
FROM tc_native.platform AS p WHERE p.singleton;

COMMIT;
