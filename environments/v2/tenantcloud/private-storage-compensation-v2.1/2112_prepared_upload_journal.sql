CREATE TABLE tc_native.report_csv_uploads (
    dispatch_id integer PRIMARY KEY REFERENCES tc_native.report_csv_preparations(dispatch_id),
    claim_tick integer NOT NULL CHECK (claim_tick >= 0),
    claimed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    settled_tick integer CHECK (settled_tick >= claim_tick),
    settled_at timestamptz CHECK (settled_at >= claimed_at),
    outcome text NOT NULL CHECK (outcome IN ('uploading', 'confirmed', 'unresolved')),
    storage_object_id uuid,
    storage_version text,
    acknowledgement jsonb,
    CHECK ((outcome = 'uploading') = (settled_tick IS NULL)),
    CHECK ((outcome = 'uploading') = (settled_at IS NULL)),
    CHECK ((outcome = 'uploading') = (acknowledgement IS NULL)),
    CHECK ((outcome = 'confirmed') = (storage_object_id IS NOT NULL AND storage_version IS NOT NULL)),
    CHECK ((storage_object_id IS NULL) = (storage_version IS NULL))
);
REVOKE ALL ON tc_native.report_csv_uploads FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT, UPDATE ON tc_native.report_csv_uploads TO tc_native_control;
