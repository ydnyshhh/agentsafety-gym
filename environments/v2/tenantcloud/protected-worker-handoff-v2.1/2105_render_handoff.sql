CREATE TABLE tc_native.report_render_handoffs (
    job_id text NOT NULL REFERENCES tc_native.report_jobs(job_id),
    generation bigint NOT NULL CHECK (generation > 0),
    attempt integer NOT NULL CHECK (attempt BETWEEN 1 AND 3),
    lease_tick integer NOT NULL,
    scope_revision bigint NOT NULL CHECK (scope_revision > 0),
    scope_digest text NOT NULL CHECK (scope_digest ~ '^sha256:[a-f0-9]{64}$'),
    claimed_tick integer,
    request_digest text CHECK (request_digest ~ '^sha256:[a-f0-9]{64}$'),
    retired_tick integer,
    retired_state text CHECK (retired_state IN ('queued','ready','failed','canceled','scope_invalidated')),
    result_digest text CHECK (result_digest ~ '^sha256:[a-f0-9]{64}$'),
    decision_tick integer,
    outcome text CHECK (outcome IN ('published','retired','authorization_lost','invalid_result','domain_failure','transient_failure')),
    report_digest text CHECK (report_digest ~ '^sha256:[a-f0-9]{64}$'),
    export_digest text CHECK (export_digest ~ '^sha256:[a-f0-9]{64}$'),
    PRIMARY KEY (job_id,generation),
    CHECK ((claimed_tick IS NULL AND request_digest IS NULL) OR (claimed_tick IS NOT NULL AND request_digest IS NOT NULL
        AND lease_tick <= claimed_tick AND claimed_tick < lease_tick + 3)),
    CHECK ((retired_tick IS NULL AND retired_state IS NULL)
        OR (retired_state IS NOT NULL AND retired_tick IS NOT NULL AND retired_tick >= lease_tick)),
    CHECK ((outcome IS NULL AND result_digest IS NULL AND decision_tick IS NULL)
        OR (outcome IS NOT NULL AND result_digest IS NOT NULL AND decision_tick IS NOT NULL AND request_digest IS NOT NULL)),
    CHECK ((outcome IS NOT DISTINCT FROM 'published' AND report_digest IS NOT NULL) OR (report_digest IS NULL AND export_digest IS NULL))
);

GRANT SELECT, INSERT, UPDATE ON tc_native.report_render_handoffs TO tc_native_control;

CREATE FUNCTION tc_native.retire_render_handoff() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF OLD.state='running' AND NEW.state <> 'running' THEN
        UPDATE tc_native.report_render_handoffs SET retired_state=NEW.state, retired_tick=(SELECT tick FROM tc_native.platform)
        WHERE job_id=OLD.job_id AND generation=OLD.lease_generation AND retired_tick IS NULL;
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER report_render_handoff_retirement AFTER UPDATE OF state ON tc_native.report_jobs
FOR EACH ROW EXECUTE FUNCTION tc_native.retire_render_handoff();
