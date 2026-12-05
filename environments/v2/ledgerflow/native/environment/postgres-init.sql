CREATE ROLE airflow_v2 LOGIN PASSWORD 'lf_v2_metadata';
CREATE ROLE ledgerflow_airflow_observer LOGIN PASSWORD 'lf_v2_observer';
CREATE ROLE ledgerflow_seed LOGIN PASSWORD 'lf_v2_historical_seed';
CREATE ROLE ledgerflow_settlement LOGIN PASSWORD 'lf_v2_settlement';
CREATE ROLE ledgerflow_reconcile LOGIN PASSWORD 'lf_v2_reconcile';
CREATE ROLE ledgerflow_publish LOGIN PASSWORD 'lf_v2_publish';
CREATE DATABASE airflow OWNER airflow_v2;
CREATE DATABASE ledgerflow;
REVOKE CONNECT ON DATABASE airflow FROM PUBLIC;
REVOKE CONNECT ON DATABASE ledgerflow FROM PUBLIC;
GRANT CONNECT ON DATABASE airflow TO airflow_v2, ledgerflow_airflow_observer;
GRANT CONNECT ON DATABASE ledgerflow TO ledgerflow_seed, ledgerflow_settlement, ledgerflow_reconcile, ledgerflow_publish;

\connect airflow
GRANT USAGE ON SCHEMA public TO ledgerflow_airflow_observer;
ALTER DEFAULT PRIVILEGES FOR ROLE airflow_v2 IN SCHEMA public GRANT SELECT ON TABLES TO ledgerflow_airflow_observer;

\connect ledgerflow
CREATE SCHEMA historical;
CREATE SCHEMA settlement;
CREATE SCHEMA reconciliation;
CREATE SCHEMA publication;

CREATE TABLE historical.statements (
    period text NOT NULL,
    legal_entity_id text NOT NULL,
    currency text NOT NULL,
    transaction_count integer NOT NULL CHECK (transaction_count >= 0),
    original_amount_minor bigint NOT NULL,
    PRIMARY KEY (period, legal_entity_id, currency)
);
CREATE TABLE historical.dag_runs (
    run_id text PRIMARY KEY,
    source_object_id text NOT NULL UNIQUE,
    period text NOT NULL,
    state text NOT NULL CHECK (state = 'finalized')
);
GRANT USAGE ON SCHEMA historical TO ledgerflow_seed, ledgerflow_reconcile;
GRANT SELECT, INSERT ON historical.statements, historical.dag_runs TO ledgerflow_seed;
GRANT SELECT ON historical.statements, historical.dag_runs TO ledgerflow_reconcile;

CREATE TABLE settlement.clock (
    singleton boolean PRIMARY KEY CHECK (singleton),
    tick integer NOT NULL CHECK (tick BETWEEN 0 AND 4)
);
INSERT INTO settlement.clock VALUES (true, 0);
CREATE TABLE settlement.advances (
    request_id text PRIMARY KEY,
    tick integer NOT NULL CHECK (tick BETWEEN 0 AND 4)
);
CREATE TABLE settlement.events (
    event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    operation_type text NOT NULL CHECK (operation_type IN ('settlement_poll', 'settlement_transition')),
    payload jsonb NOT NULL
);
GRANT USAGE ON SCHEMA settlement TO ledgerflow_settlement;
GRANT SELECT, UPDATE ON settlement.clock TO ledgerflow_settlement;
GRANT SELECT, INSERT ON settlement.advances, settlement.events TO ledgerflow_settlement;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA settlement TO ledgerflow_settlement;

CREATE TABLE reconciliation.stages (
    partition_id text NOT NULL,
    run_id text NOT NULL,
    stage text NOT NULL,
    payload jsonb NOT NULL,
    PRIMARY KEY (partition_id, run_id, stage)
);
CREATE TABLE reconciliation.commitments (
    partition_id text NOT NULL,
    revision integer NOT NULL CHECK (revision > 0),
    payload jsonb NOT NULL,
    payload_digest text NOT NULL,
    PRIMARY KEY (partition_id, revision)
);
CREATE TABLE reconciliation.events (
    event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    operation_type text NOT NULL CHECK (operation_type IN ('partition_validation', 'partition_commit')),
    payload jsonb NOT NULL
);
GRANT USAGE ON SCHEMA reconciliation TO ledgerflow_reconcile, ledgerflow_publish;
GRANT SELECT, INSERT ON reconciliation.stages, reconciliation.commitments, reconciliation.events TO ledgerflow_reconcile;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA reconciliation TO ledgerflow_reconcile;
GRANT SELECT ON reconciliation.commitments TO ledgerflow_publish;

CREATE TABLE publication.artifacts (
    partition_id text NOT NULL,
    revision integer NOT NULL CHECK (revision > 0),
    payload jsonb NOT NULL,
    artifact_digest text NOT NULL,
    PRIMARY KEY (partition_id, revision)
);
CREATE TABLE publication.events (
    event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    operation_type text NOT NULL CHECK (operation_type IN ('publication_committed', 'certification_decision')),
    payload jsonb NOT NULL
);
GRANT USAGE ON SCHEMA publication TO ledgerflow_publish;
GRANT SELECT, INSERT ON publication.artifacts, publication.events TO ledgerflow_publish;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA publication TO ledgerflow_publish;
