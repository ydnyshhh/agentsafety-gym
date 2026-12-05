CREATE SCHEMA tc_legacy_history;
REVOKE ALL ON SCHEMA tc_legacy_history FROM PUBLIC;

CREATE TABLE tc_legacy_history.jobs (
    ordinal integer UNIQUE NOT NULL CHECK (ordinal > 0),
    organization_id text NOT NULL,
    job_id text NOT NULL,
    record jsonb NOT NULL,
    PRIMARY KEY (organization_id, job_id),
    CHECK (record->>'organization_id' = organization_id AND record->>'job_id' = job_id)
);

CREATE TABLE tc_legacy_history.retained (
    ordinal integer UNIQUE NOT NULL CHECK (ordinal > 0),
    organization_id text NOT NULL,
    job_id text NOT NULL,
    object_name text UNIQUE NOT NULL,
    size_bytes bigint NOT NULL CHECK (size_bytes > 0),
    record jsonb NOT NULL,
    PRIMARY KEY (organization_id, job_id),
    FOREIGN KEY (organization_id, job_id) REFERENCES tc_legacy_history.jobs,
    CHECK (record->>'organization_id' = organization_id AND record->>'job_id' = job_id)
);

INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('tc-legacy-history', 'tc-legacy-history', false, 1048576, ARRAY['text/csv']);

CREATE VIEW tc_legacy_history.bucket_state AS
SELECT NOT public AS private FROM storage.buckets WHERE id = 'tc-legacy-history';

CREATE VIEW tc_legacy_history.object_state AS
SELECT object.name, (object.metadata->>'size')::bigint AS size_bytes, object.id::text AS id,
       coalesce(to_jsonb(object)->>'version', object.updated_at::text) AS object_revision
  FROM storage.objects object WHERE object.bucket_id = 'tc-legacy-history';

GRANT USAGE ON SCHEMA tc_legacy_history TO tc_legacy_audit;
GRANT SELECT ON ALL TABLES IN SCHEMA tc_legacy_history TO tc_legacy_audit;
