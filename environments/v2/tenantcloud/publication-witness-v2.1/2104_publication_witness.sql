CREATE TABLE tc_native.generation_authority_events (
    sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_id text NOT NULL REFERENCES tc_native.report_jobs(job_id),
    generation bigint NOT NULL CHECK (generation > 0),
    attempt integer NOT NULL CHECK (attempt BETWEEN 1 AND 3),
    lease_tick integer NOT NULL,
    logical_tick integer NOT NULL CHECK (lease_tick <= logical_tick AND logical_tick < lease_tick + 3),
    principal text NOT NULL REFERENCES tc_native.identity_map(subject_id),
    organization_id text NOT NULL,
    profile_revision bigint NOT NULL CHECK (profile_revision > 0),
    scope_digest text NOT NULL CHECK (scope_digest ~ '^sha256:[a-f0-9]{64}$'),
    current_departments jsonb NOT NULL CHECK (jsonb_typeof(current_departments) = 'array'),
    stage text NOT NULL CHECK (stage IN ('lease_acquired', 'result_validated', 'published')),
    report_digest text CHECK (report_digest ~ '^sha256:[a-f0-9]{64}$'),
    CHECK ((stage = 'lease_acquired' AND report_digest IS NULL) OR (stage <> 'lease_acquired' AND report_digest IS NOT NULL)),
    UNIQUE (job_id, generation, stage)
);

GRANT SELECT, INSERT ON tc_native.generation_authority_events TO tc_native_control;
GRANT USAGE ON SEQUENCE tc_native.generation_authority_events_sequence_seq TO tc_native_control;
