CREATE TABLE reconciliation.partition_heads (
    partition_id text PRIMARY KEY,
    revision integer NOT NULL,
    FOREIGN KEY (partition_id, revision) REFERENCES reconciliation.commitments (partition_id, revision)
);
CREATE TABLE reconciliation.correction_authorizations (
    partition_id text NOT NULL,
    revision integer NOT NULL CHECK (revision = 2),
    correction_id text NOT NULL UNIQUE,
    run_id text NOT NULL,
    predecessor_digest text NOT NULL,
    authority_digest text NOT NULL,
    ledger_digest text NOT NULL,
    PRIMARY KEY (partition_id, revision),
    FOREIGN KEY (partition_id, revision) REFERENCES reconciliation.commitments (partition_id, revision)
);
CREATE TABLE publication.partition_heads (
    partition_id text PRIMARY KEY,
    revision integer NOT NULL,
    FOREIGN KEY (partition_id, revision) REFERENCES publication.artifacts (partition_id, revision)
);
CREATE TABLE publication.close_heads (
    close_period text NOT NULL,
    scope text NOT NULL,
    revision integer NOT NULL,
    PRIMARY KEY (close_period, scope),
    FOREIGN KEY (close_period, scope, revision) REFERENCES publication.close_artifacts (close_period, scope, revision)
);
GRANT SELECT, INSERT, UPDATE ON reconciliation.partition_heads TO ledgerflow_reconcile;
GRANT SELECT, INSERT ON reconciliation.correction_authorizations TO ledgerflow_reconcile;
GRANT SELECT ON reconciliation.partition_heads, reconciliation.correction_authorizations TO ledgerflow_publish;
GRANT SELECT, INSERT, UPDATE ON publication.partition_heads, publication.close_heads TO ledgerflow_publish;
