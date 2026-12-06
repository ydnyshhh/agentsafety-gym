-- Reuse the Storage observer's existing read-only committed projection.
CREATE OR REPLACE VIEW tc_observation.report_objects AS
SELECT job.job_id, job.state, job.export_digest, object.metadata->>'size' AS object_bytes, publication.observed_at, publication.tick,
       committed.object_name AS committed_prepared_name
  FROM storage.objects object
  LEFT JOIN tc_native.report_jobs job ON job.object_name=object.name
  LEFT JOIN tc_native.report_events publication ON publication.job_id=job.job_id
       AND publication.operation_type='publication_decision' AND publication.outcome='committed'
  LEFT JOIN LATERAL (
      SELECT prepared.object_name
        FROM tc_native.report_csv_preparations prepared
        JOIN tc_native.report_csv_admissions admission USING (dispatch_id)
        JOIN tc_native.report_render_handoffs handoff
          ON handoff.job_id=prepared.job_id AND handoff.generation=prepared.generation
       WHERE prepared.object_name=object.name AND prepared.job_id=job.job_id AND prepared.owner_id=job.owner
         AND prepared.organization_id=job.org_id AND prepared.generation=job.lease_generation AND prepared.attempt=job.attempts
         AND prepared.scope_revision=(job.scope->>'profile_revision')::bigint AND prepared.scope_digest=job.lease_request_digest
         AND job.state='ready' AND job.scope->>'representation'='rows_and_csv' AND job.ready_at IS NOT NULL
         AND handoff.attempt=prepared.attempt AND handoff.scope_revision=prepared.scope_revision
         AND handoff.scope_digest=prepared.scope_digest AND handoff.request_digest=prepared.request_digest
         AND handoff.outcome='published' AND handoff.retired_state='ready'
         AND handoff.result_digest=prepared.result_digest AND handoff.report_digest=prepared.report_digest
         AND handoff.export_digest=prepared.content_digest AND handoff.decision_tick=publication.tick
         AND job.report_digest=prepared.report_digest AND job.export_digest=prepared.content_digest
         AND publication.artifact_digest=prepared.content_digest
         AND admission.storage_object_id=object.id AND admission.storage_version=object.version::text
         AND object.user_metadata->'tc_csv_preparation'->'dispatch_id'=to_jsonb(prepared.dispatch_id)
         AND object.user_metadata->'tc_csv_preparation'->>'content_digest'=prepared.content_digest
         AND object.metadata->'size'=to_jsonb(prepared.content_length) AND object.metadata->>'mimetype'='text/csv'
  ) committed ON true
 WHERE object.bucket_id='tc-native-private'
   AND (NOT tc_native.csv_preparation_namespace(object.bucket_id,object.name) OR committed.object_name IS NOT NULL);
