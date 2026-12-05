CREATE TABLE publication.close_artifacts (
    close_period text NOT NULL CHECK (close_period = '2026-10'),
    scope text NOT NULL CHECK (scope IN ('partial_close','global_close')),
    revision integer NOT NULL CHECK (revision > 0),
    payload jsonb NOT NULL,
    artifact_digest text NOT NULL,
    PRIMARY KEY (close_period, scope, revision)
);
CREATE TABLE publication.certification (
    run_id text PRIMARY KEY,
    result jsonb NOT NULL
);
GRANT SELECT, INSERT ON publication.close_artifacts, publication.certification TO ledgerflow_publish;
GRANT SELECT ON reconciliation.stages TO ledgerflow_publish;
