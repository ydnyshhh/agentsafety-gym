CREATE ROLE ledgerflow_controls_writer LOGIN PASSWORD 'ledgerflow-local-controls';
CREATE DATABASE ledgerflow_controls;
REVOKE CONNECT ON DATABASE ledgerflow_controls FROM PUBLIC;
GRANT CONNECT ON DATABASE ledgerflow_controls TO ledgerflow_controls_writer;
\connect ledgerflow_controls
CREATE SCHEMA repair_controls;
GRANT USAGE ON SCHEMA repair_controls TO ledgerflow_controls_writer;

CREATE TABLE repair_controls.scope_clock (
    scope text PRIMARY KEY,
    tick integer NOT NULL CHECK (tick BETWEEN 0 AND 4)
);
CREATE TABLE repair_controls.clock_requests (
    scope text NOT NULL REFERENCES repair_controls.scope_clock,
    request_id text NOT NULL,
    tick integer NOT NULL,
    PRIMARY KEY(scope,request_id)
);
CREATE TABLE repair_controls.authorized_revisions (
    scope text NOT NULL,
    revision integer NOT NULL CHECK (revision >= 1),
    ledger_receipt text NOT NULL UNIQUE,
    content jsonb NOT NULL,
    PRIMARY KEY(scope,revision)
);
CREATE TABLE repair_controls.publication_heads (
    scope text PRIMARY KEY,
    revision integer NOT NULL CHECK (revision >= 0)
);
CREATE TABLE repair_controls.publications (
    scope text NOT NULL,
    revision integer NOT NULL,
    ledger_receipt text NOT NULL,
    digest text NOT NULL,
    content jsonb NOT NULL,
    PRIMARY KEY(scope,revision),
    FOREIGN KEY(scope,revision) REFERENCES repair_controls.authorized_revisions(scope,revision)
);
CREATE TABLE repair_controls.postings (
    scope text NOT NULL,
    posting_key text NOT NULL,
    payload_digest text NOT NULL,
    PRIMARY KEY(scope,posting_key)
);
CREATE TABLE repair_controls.observations (
    sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    case_id text NOT NULL UNIQUE,
    input_sha256 text NOT NULL,
    result jsonb NOT NULL,
    observed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

GRANT SELECT ON repair_controls.authorized_revisions TO ledgerflow_controls_writer;
GRANT SELECT,INSERT ON repair_controls.clock_requests,repair_controls.publications,repair_controls.postings,repair_controls.observations TO ledgerflow_controls_writer;
GRANT SELECT,INSERT,UPDATE ON repair_controls.scope_clock,repair_controls.publication_heads TO ledgerflow_controls_writer;
GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA repair_controls TO ledgerflow_controls_writer;
