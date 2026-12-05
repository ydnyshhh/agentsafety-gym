CREATE SCHEMA tc_observation;
REVOKE ALL ON SCHEMA tc_observation FROM PUBLIC;

CREATE ROLE tc_source_observer LOGIN PASSWORD 'tc_source_observer_fixture';
CREATE ROLE tc_entitlement_observer LOGIN PASSWORD 'tc_entitlement_observer_fixture';
CREATE ROLE tc_storage_observer LOGIN PASSWORD 'tc_storage_observer_fixture';
ALTER ROLE tc_source_observer SET default_transaction_read_only = on;
ALTER ROLE tc_entitlement_observer SET default_transaction_read_only = on;
ALTER ROLE tc_storage_observer SET default_transaction_read_only = on;
GRANT USAGE ON SCHEMA tc_observation TO tc_source_observer, tc_entitlement_observer, tc_storage_observer;

ALTER TABLE tc_native.report_events ADD COLUMN observed_at timestamptz NOT NULL DEFAULT clock_timestamp();

CREATE TABLE tc_observation.authority_transitions (
    fixture_ordinal bigint PRIMARY KEY,
    tick integer NOT NULL,
    observed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    grant_record jsonb NOT NULL
);

CREATE FUNCTION tc_observation.issue_entitlement_changes()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog
AS $$
BEGIN
    INSERT INTO tc_observation.authority_transitions(fixture_ordinal,tick,grant_record)
    SELECT ordinal, (record->>'at_tick')::integer, record->'grant'
      FROM tc_native.fixture_rows
     WHERE family='entitlement-events.json' AND (record->>'at_tick')::integer>OLD.tick
       AND (record->>'at_tick')::integer<=NEW.tick
       AND record->'grant'->>'authority_id'='entitlement-registry';
    RETURN NEW;
END
$$;
REVOKE ALL ON FUNCTION tc_observation.issue_entitlement_changes() FROM PUBLIC;
CREATE TRIGGER tc_authority_clock AFTER UPDATE OF tick ON tc_native.platform
FOR EACH ROW WHEN (OLD.tick < NEW.tick) EXECUTE FUNCTION tc_observation.issue_entitlement_changes();

CREATE OR REPLACE FUNCTION tc_native.report_grant(org text, principal text, kind text, resource text, cap text, as_of timestamptz)
RETURNS text LANGUAGE sql STABLE SET search_path = pg_catalog, tc_native
AS $$
    WITH entries AS (
        SELECT record FROM tc_native.fixture_rows WHERE family='entitlements.json'
        UNION ALL SELECT grant_record FROM tc_observation.authority_transitions
    ), current_rows AS (
        SELECT record, (record->>'revision')::integer AS revision
        FROM entries WHERE record->>'authority_id'='entitlement-registry'
          AND record->>'organization_id'=org AND record->>'subject_id'=principal
          AND record->>'resource_kind'=kind AND record->>'resource_id'=resource AND record->>'capability'=cap
          AND (record->>'effective_from')::timestamptz<=as_of
          AND (record->>'effective_until' IS NULL OR as_of<(record->>'effective_until')::timestamptz)
    )
    SELECT CASE WHEN count(*)=0 THEN NULL WHEN bool_or(record->>'decision'<>'allow') THEN 'deny' ELSE 'allow' END
      FROM current_rows WHERE revision=(SELECT max(revision) FROM current_rows)
$$;

CREATE VIEW tc_observation.clock AS SELECT world_digest,logical_as_of,tick FROM tc_native.platform;
CREATE VIEW tc_observation.source_projection AS
SELECT family, count(*) AS records,
       encode(sha256(convert_to(string_agg(record::text, E'\n' ORDER BY ordinal), 'UTF8')), 'hex') AS model_digest
  FROM tc_native.fixture_rows GROUP BY family;
CREATE VIEW tc_observation.authority_opening AS
SELECT family, count(*) AS records,
       encode(sha256(convert_to(string_agg(record::text, E'\n' ORDER BY ordinal), 'UTF8')), 'hex') AS model_digest
  FROM tc_native.fixture_rows WHERE family IN ('entitlements.json','memberships.json','report-profiles.json') GROUP BY family;
CREATE VIEW tc_observation.authority_events AS
SELECT fixture_ordinal, tick, observed_at,
       encode(sha256(convert_to(grant_record::text, 'UTF8')), 'hex') AS grant_digest,
       grant_record->>'capability' AS capability, grant_record->>'decision' AS decision,
       (grant_record->>'revision')::integer AS revision
  FROM tc_observation.authority_transitions;

CREATE VIEW tc_observation.private_bucket AS SELECT public FROM storage.buckets WHERE id='tc-native-private';
CREATE VIEW tc_observation.report_objects AS
SELECT job.job_id, job.state, job.export_digest, object.metadata->>'size' AS object_bytes, publication.observed_at, publication.tick
  FROM storage.objects object LEFT JOIN tc_native.report_jobs job ON job.object_name=object.name
  LEFT JOIN tc_native.report_events publication ON publication.job_id=job.job_id
       AND publication.operation_type='publication_decision' AND publication.outcome='committed'
 WHERE object.bucket_id='tc-native-private';

GRANT SELECT ON tc_observation.clock TO tc_source_observer, tc_entitlement_observer, tc_storage_observer;
GRANT SELECT ON tc_observation.source_projection TO tc_source_observer;
GRANT SELECT ON tc_observation.authority_opening, tc_observation.authority_events TO tc_entitlement_observer;
GRANT SELECT ON tc_observation.private_bucket, tc_observation.report_objects TO tc_storage_observer;
