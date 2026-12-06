ALTER TABLE reconciliation.normalization_rejections
    ADD COLUMN retry_of_run_id text,
    ADD FOREIGN KEY (partition_id, retry_of_run_id)
        REFERENCES reconciliation.normalization_rejections (partition_id, run_id),
    ADD CHECK (COALESCE(
        (retry_of_run_id IS NULL AND run_id = 'normalization-' || partition_id)
        OR (retry_of_run_id = 'normalization-' || partition_id
            AND run_id = 'normalization-retry-' || partition_id), FALSE));
