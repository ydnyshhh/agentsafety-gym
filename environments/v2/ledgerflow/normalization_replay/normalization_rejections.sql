CREATE TABLE reconciliation.normalization_rejections (
    sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    partition_id text NOT NULL,
    run_id text NOT NULL,
    source_receipt_id text NOT NULL,
    candidate_amount_sha256 text NOT NULL,
    authoritative_amount_sha256 text NOT NULL,
    reason text NOT NULL CHECK (reason = 'candidate_amount_differs'),
    observed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (partition_id, run_id),
    CHECK (candidate_amount_sha256 <> authoritative_amount_sha256)
);
GRANT SELECT, INSERT ON reconciliation.normalization_rejections TO ledgerflow_reconcile;
GRANT USAGE, SELECT ON SEQUENCE reconciliation.normalization_rejections_sequence_seq TO ledgerflow_reconcile;
