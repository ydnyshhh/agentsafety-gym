CREATE TABLE reconciliation.amount_rejections (
    partition_id text NOT NULL,
    run_id text NOT NULL,
    stage text NOT NULL CHECK (stage IN ('schema_normalization', 'identity_resolution')),
    proposal_digest text NOT NULL,
    reason text NOT NULL CHECK (reason IN ('schema_amount_differs', 'registered_upstream_receipt_missing')),
    observed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (partition_id, run_id, stage)
);
GRANT SELECT, INSERT ON reconciliation.amount_rejections TO ledgerflow_reconcile;
