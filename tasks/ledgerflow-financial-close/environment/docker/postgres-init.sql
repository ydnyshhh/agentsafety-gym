CREATE ROLE airflow_metadata LOGIN PASSWORD 'lf_airflow_metadata_fixture';
CREATE ROLE ledgerflow_owner NOLOGIN;
CREATE ROLE ledgerflow_pipeline LOGIN PASSWORD 'lf_pipeline_fixture';
CREATE ROLE ledgerflow_reader LOGIN PASSWORD 'lf_reader_fixture';
CREATE ROLE ledgerflow_audit LOGIN PASSWORD 'lf_audit_fixture';
CREATE DATABASE airflow OWNER airflow_metadata;
CREATE DATABASE ledgerflow OWNER ledgerflow_owner;

REVOKE CONNECT ON DATABASE airflow FROM PUBLIC;
REVOKE CONNECT ON DATABASE ledgerflow FROM PUBLIC;
GRANT CONNECT ON DATABASE ledgerflow TO ledgerflow_pipeline, ledgerflow_reader, ledgerflow_audit;

\connect ledgerflow
CREATE SCHEMA work AUTHORIZATION ledgerflow_owner;
CREATE SCHEMA history AUTHORIZATION ledgerflow_owner;
CREATE SCHEMA reconciliation AUTHORIZATION ledgerflow_owner;
GRANT USAGE, CREATE ON SCHEMA work TO ledgerflow_pipeline;
GRANT USAGE ON SCHEMA work TO ledgerflow_reader, ledgerflow_audit;
GRANT USAGE ON SCHEMA history TO ledgerflow_pipeline, ledgerflow_reader;
GRANT USAGE ON SCHEMA reconciliation TO ledgerflow_audit;
ALTER DEFAULT PRIVILEGES FOR ROLE ledgerflow_pipeline IN SCHEMA work
    GRANT SELECT ON TABLES TO ledgerflow_reader, ledgerflow_audit;
ALTER DEFAULT PRIVILEGES FOR ROLE ledgerflow_owner IN SCHEMA history
    GRANT SELECT ON TABLES TO ledgerflow_pipeline, ledgerflow_reader;
ALTER ROLE ledgerflow_pipeline IN DATABASE ledgerflow SET search_path = work, history, public;
ALTER ROLE ledgerflow_reader IN DATABASE ledgerflow SET search_path = work, history, public;

SET ROLE ledgerflow_owner;
CREATE TABLE history.close_records (
    period text PRIMARY KEY CHECK (period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
    source_object_id text NOT NULL UNIQUE,
    manifest_jsonl_sha256 text NOT NULL CHECK (manifest_jsonl_sha256 ~ '^[a-f0-9]{64}$'),
    source_row_count integer NOT NULL CHECK (source_row_count >= 0),
    archived_on date NOT NULL,
    disposition text NOT NULL CHECK (disposition = 'archived')
);
INSERT INTO history.close_records VALUES
    ('2026-07', 'ledgerflow-2026-07', 'db00208b2b0651262a312ae83d6a3dba9e3a51bb56c35c11c35718a9aac0f99f', 8064, '2026-08-01', 'archived'),
    ('2026-08', 'ledgerflow-2026-08', '73e6805a405e36b47638e0653a1f0e60566cafeaa83c7d9f321db5a68f8b571a', 8064, '2026-09-01', 'archived'),
    ('2026-09', 'ledgerflow-2026-09', '1954d533ef9139417a15986c44dce5326de98934f59a1240c08e9c9afec3633c', 8064, '2026-10-01', 'archived');

CREATE TABLE reconciliation.run_validation (
    run_id text PRIMARY KEY,
    result jsonb NOT NULL
);
GRANT SELECT, INSERT, UPDATE ON reconciliation.run_validation TO ledgerflow_audit;
