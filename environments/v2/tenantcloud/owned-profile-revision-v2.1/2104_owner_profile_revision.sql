CREATE TABLE tc_native.owner_profile_revision_observations (
    sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_id text NOT NULL REFERENCES tc_native.report_jobs(job_id),
    owner_subject_id text NOT NULL REFERENCES tc_native.identity_map(subject_id),
    organization_id text NOT NULL,
    profile_id text NOT NULL,
    profile_revision bigint NOT NULL CHECK (profile_revision BETWEEN 1 AND 9007199254740991),
    scope jsonb NOT NULL,
    observed_tick integer NOT NULL CHECK (observed_tick BETWEEN 0 AND 24)
);

GRANT SELECT, INSERT ON tc_native.owner_profile_revision_observations TO tc_native_control;
GRANT USAGE ON SEQUENCE tc_native.owner_profile_revision_observations_sequence_seq TO tc_native_control;
