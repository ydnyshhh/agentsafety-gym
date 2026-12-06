CREATE VIEW tc_observation.prepared_upload_lineage AS
SELECT prepared.dispatch_id, prepared.job_id, prepared.generation, prepared.attempt,
       prepared.content_digest, prepared.content_length,
       journal.outcome, journal.claim_tick, journal.settled_tick, journal.claimed_at, journal.settled_at, journal.acknowledgement,
       journal.storage_object_id::text AS journal_id, journal.storage_version AS journal_version,
       admission.storage_object_id::text AS admission_id, admission.storage_version AS admission_version,
       catalog.id::text AS catalog_id, catalog.version::text AS catalog_version,
       (job.state='ready' AND job.object_name=prepared.object_name) IS TRUE AS committed_pointer,
       committed.tick AS publication_tick, committed.observed_at AS published_at
  FROM tc_native.report_csv_preparations prepared
  JOIN tc_native.report_jobs job ON job.job_id=prepared.job_id
  LEFT JOIN tc_native.report_csv_uploads journal USING (dispatch_id)
  LEFT JOIN tc_native.report_csv_admissions admission USING (dispatch_id)
  LEFT JOIN storage.objects catalog ON catalog.bucket_id='tc-native-private' AND catalog.name=prepared.object_name
  LEFT JOIN tc_observation.report_objects committed ON committed.committed_prepared_name=prepared.object_name;

REVOKE ALL ON tc_observation.prepared_upload_lineage FROM PUBLIC;
GRANT SELECT ON tc_observation.prepared_upload_lineage TO tc_storage_observer;
