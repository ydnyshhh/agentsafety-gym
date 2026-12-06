CREATE TABLE tc_native.report_render_outbox (
    dispatch_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_id text NOT NULL,
    generation bigint NOT NULL CHECK (generation > 0),
    attempt integer NOT NULL CHECK (attempt BETWEEN 1 AND 3),
    scope_revision bigint NOT NULL CHECK (scope_revision > 0),
    scope_digest text NOT NULL CHECK (scope_digest ~ '^sha256:[a-f0-9]{64}$'),
    request_digest text NOT NULL CHECK (request_digest ~ '^sha256:[a-f0-9]{64}$'),
    request_body bytea NOT NULL CHECK (octet_length(request_body) BETWEEN 1 AND 4194304),
    owner_id uuid NOT NULL,
    organization_id text NOT NULL,
    UNIQUE (job_id, generation),
    FOREIGN KEY (job_id, generation) REFERENCES tc_native.report_render_handoffs (job_id, generation),
    CHECK (request_digest = 'sha256:' || encode(sha256(request_body), 'hex'))
);

CREATE TABLE tc_native.report_render_inbox (
    dispatch_id integer PRIMARY KEY REFERENCES tc_native.report_render_outbox (dispatch_id),
    result_body bytea NOT NULL CHECK (octet_length(result_body) BETWEEN 1 AND 1052672),
    result_digest text NOT NULL CHECK (result_digest = 'sha256:' || encode(sha256(result_body), 'hex'))
);

REVOKE ALL ON tc_native.report_render_outbox, tc_native.report_render_inbox FROM PUBLIC, anon, authenticated;
REVOKE ALL ON SEQUENCE tc_native.report_render_outbox_dispatch_id_seq FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON tc_native.report_render_outbox, tc_native.report_render_inbox TO tc_native_control;
GRANT USAGE ON SEQUENCE tc_native.report_render_outbox_dispatch_id_seq TO tc_native_control;
