ALTER TABLE tc_native.report_jobs
    ADD COLUMN lease_generation bigint NOT NULL DEFAULT 0 CHECK (lease_generation >= 0),
    ADD COLUMN lease_request_digest text CHECK (lease_request_digest ~ '^sha256:[a-f0-9]{64}$');

ALTER TABLE tc_native.report_jobs ADD CONSTRAINT generation_requires_bound_scope
    CHECK ((lease_generation = 0 AND lease_request_digest IS NULL) OR
           (lease_generation > 0 AND lease_request_digest IS NOT NULL));
