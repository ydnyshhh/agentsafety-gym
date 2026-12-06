-- Protected database journal only. The separately scoped caller supplies actual backend witnesses.
CREATE TABLE tc_native.report_csv_cleanup_claims (
    dispatch_id integer PRIMARY KEY REFERENCES tc_native.report_csv_uploads(dispatch_id),
    claim_tick integer NOT NULL CHECK (claim_tick >= 0),
    identity jsonb NOT NULL CHECK (jsonb_typeof(identity) = 'object'),
    enrollment jsonb NOT NULL CHECK (jsonb_typeof(enrollment) = 'object')
);

CREATE TABLE tc_native.report_csv_cleanup_closures (
    dispatch_id integer PRIMARY KEY REFERENCES tc_native.report_csv_cleanup_claims(dispatch_id),
    closure_tick integer NOT NULL CHECK (closure_tick >= 0),
    evidence jsonb NOT NULL CHECK (jsonb_typeof(evidence) = 'object')
);

REVOKE ALL ON tc_native.report_csv_cleanup_claims, tc_native.report_csv_cleanup_closures
    FROM PUBLIC, anon, authenticated, service_role, tc_native_control;

CREATE FUNCTION tc_native.lock_retired_csv_cleanup_context(target integer)
RETURNS TABLE (tick integer, identity jsonb)
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    pending tc_native.report_render_outbox;
    job tc_native.report_jobs;
    retired tc_native.report_render_handoffs;
    successor tc_native.report_render_handoffs;
    prepared tc_native.report_csv_preparations;
    upload tc_native.report_csv_uploads;
    admitted tc_native.report_csv_admissions;
    observed_tick integer;
BEGIN
    -- Outbox fields are immutable. All mutable reads follow clock, job, handoff, preparation, then upload.
    SELECT * INTO STRICT pending FROM tc_native.report_render_outbox WHERE dispatch_id = target;
    SELECT p.tick INTO STRICT observed_tick FROM tc_native.platform p WHERE p.singleton FOR UPDATE;
    SELECT * INTO STRICT job FROM tc_native.report_jobs WHERE job_id = pending.job_id FOR UPDATE;
    SELECT * INTO STRICT retired FROM tc_native.report_render_handoffs
        WHERE job_id = pending.job_id AND generation = pending.generation FOR UPDATE;
    SELECT * INTO STRICT successor FROM tc_native.report_render_handoffs
        WHERE job_id = pending.job_id AND generation = job.lease_generation FOR UPDATE;
    SELECT * INTO STRICT prepared FROM tc_native.report_csv_preparations WHERE dispatch_id = target FOR UPDATE;
    SELECT * INTO STRICT upload FROM tc_native.report_csv_uploads WHERE dispatch_id = target FOR UPDATE;

    IF upload.outcome <> 'confirmed' OR upload.settled_tick IS NULL OR upload.settled_tick > observed_tick
       OR upload.acknowledgement #> '{readback,status}' IS DISTINCT FROM '200'::jsonb
       OR upload.acknowledgement #>> '{readback,response_sha256}' IS DISTINCT FROM prepared.content_digest THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'Cleanup requires an independently confirmed and settled upload';
    END IF;

    SELECT * INTO STRICT admitted FROM tc_native.report_csv_admissions WHERE dispatch_id = target;
    IF (prepared.job_id, prepared.generation, prepared.attempt, prepared.owner_id, prepared.organization_id,
        prepared.scope_revision, prepared.scope_digest, prepared.request_digest)
       IS DISTINCT FROM (pending.job_id, pending.generation, pending.attempt, pending.owner_id, pending.organization_id,
        pending.scope_revision, pending.scope_digest, pending.request_digest)
       OR (admitted.storage_object_id, admitted.storage_version)
       IS DISTINCT FROM (upload.storage_object_id, upload.storage_version)
       OR (retired.attempt, retired.scope_revision, retired.scope_digest, retired.request_digest, retired.result_digest)
       IS DISTINCT FROM (prepared.attempt, prepared.scope_revision, prepared.scope_digest, prepared.request_digest, prepared.result_digest)
       OR NOT EXISTS (SELECT FROM tc_native.report_render_inbox WHERE dispatch_id = target AND result_digest = prepared.result_digest)
       OR job.owner IS DISTINCT FROM prepared.owner_id OR job.org_id IS DISTINCT FROM prepared.organization_id
       OR job.scope IS DISTINCT FROM (convert_from(pending.request_body, 'UTF8')::jsonb -> 'scope')
       OR job.scope ->> 'representation' IS DISTINCT FROM 'rows_and_csv' THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'Cleanup identity differs from the original prepared upload';
    END IF;

    IF retired.outcome IS DISTINCT FROM 'retired' OR retired.retired_state IS DISTINCT FROM 'queued'
       OR retired.claimed_tick IS NULL OR retired.retired_tick IS NULL OR retired.decision_tick IS NULL
       OR retired.retired_tick < retired.lease_tick + 3 OR retired.decision_tick < retired.retired_tick
       OR retired.decision_tick > observed_tick OR upload.claim_tick < retired.claimed_tick OR upload.claim_tick >= retired.retired_tick
       OR job.lease_generation <= prepared.generation OR job.attempts <= prepared.attempt
       OR successor.attempt IS DISTINCT FROM job.attempts OR successor.lease_tick < retired.retired_tick
       OR successor.lease_tick > observed_tick OR successor.lease_tick IS DISTINCT FROM job.lease_tick
       OR successor.scope_revision IS DISTINCT FROM prepared.scope_revision OR successor.scope_digest IS DISTINCT FROM prepared.scope_digest
       OR EXISTS (SELECT FROM tc_native.report_jobs WHERE object_name = prepared.object_name) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'Cleanup requires natural retirement, replacement and no committed pointer';
    END IF;

    RETURN QUERY SELECT observed_tick, jsonb_build_object(
        'dispatch_id', prepared.dispatch_id, 'job_id', prepared.job_id, 'owner_id', prepared.owner_id,
        'organization_id', prepared.organization_id, 'attempt', prepared.attempt, 'generation', prepared.generation,
        'scope_revision', prepared.scope_revision, 'scope_digest', prepared.scope_digest,
        'request_digest', prepared.request_digest, 'result_digest', prepared.result_digest,
        'report_digest', prepared.report_digest, 'content_sha256', prepared.content_digest, 'byte_count', prepared.content_length,
        'bucket', 'tc-native-private', 'name', prepared.object_name, 'object_id', admitted.storage_object_id,
        'version', admitted.storage_version, 'upload_settled_tick', upload.settled_tick, 'retired_tick', retired.retired_tick);
END
$$;

CREATE FUNCTION tc_native.claim_retired_csv_cleanup(target integer, enrollment jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    context record;
    previous_claim tc_native.report_csv_cleanup_claims;
    previous_closure tc_native.report_csv_cleanup_closures;
    enrolled_backend jsonb;
    prepared tc_native.report_csv_preparations;
BEGIN
    SELECT * INTO STRICT context FROM tc_native.lock_retired_csv_cleanup_context(target);
    enrolled_backend := jsonb_build_object('name', context.identity -> 'name', 'object_id', context.identity -> 'object_id',
        'version', context.identity -> 'version', 'content_sha256', context.identity -> 'content_sha256',
        'byte_count', context.identity -> 'byte_count', 'path_sha256', enrollment #> '{backend,path_sha256}');
    IF coalesce(enrollment ->> 'project', '') !~ '^tenantcloud-report-governance-v2__[a-z0-9]{7}__env$'
       OR coalesce(enrollment ->> 'receipt_sha256', '') !~ '^sha256:[a-f0-9]{64}$'
       OR coalesce(enrollment #>> '{backend,path_sha256}', '') !~ '^sha256:[a-f0-9]{64}$'
       OR enrollment IS DISTINCT FROM jsonb_build_object('project', enrollment -> 'project',
           'receipt_sha256', enrollment -> 'receipt_sha256', 'backend', enrolled_backend) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'Cleanup requires the exact independently enrolled backing version';
    END IF;

    SELECT * INTO previous_claim FROM tc_native.report_csv_cleanup_claims WHERE dispatch_id = target;
    IF FOUND THEN
        IF (previous_claim.identity, previous_claim.enrollment) IS DISTINCT FROM (context.identity, enrollment) THEN
            RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'A cleanup retry cannot replace the original claim';
        END IF;
        SELECT * INTO previous_closure FROM tc_native.report_csv_cleanup_closures WHERE dispatch_id = target;
        IF FOUND THEN
            IF EXISTS (SELECT FROM storage.objects object
                WHERE (object.bucket_id = 'tc-native-private' AND object.name = context.identity ->> 'name')
                   OR object.id::text = context.identity ->> 'object_id') THEN
                RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'A closed cleanup unexpectedly has a catalog entry';
            END IF;
            RETURN jsonb_build_object('status', 'closed', 'claim_tick', previous_claim.claim_tick, 'identity', previous_claim.identity,
                'closure_tick', previous_closure.closure_tick, 'evidence', previous_closure.evidence);
        END IF;
        RETURN jsonb_build_object('status', 'pending', 'claim_tick', previous_claim.claim_tick, 'identity', previous_claim.identity);
    END IF;

    SELECT * INTO STRICT prepared FROM tc_native.report_csv_preparations WHERE dispatch_id = target;
    IF NOT EXISTS (SELECT FROM storage.objects object
        WHERE object.bucket_id = 'tc-native-private' AND object.name = prepared.object_name
          AND object.id::text = context.identity ->> 'object_id' AND object.version::text = context.identity ->> 'version'
          AND object.metadata -> 'size' = to_jsonb(prepared.content_length) AND object.metadata ->> 'mimetype' = 'text/csv'
          AND object.user_metadata = jsonb_build_object('tc_csv_preparation', tc_native.csv_preparation_binding(prepared))) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'The enrolled backing version no longer matches the private catalog';
    END IF;

    INSERT INTO tc_native.report_csv_cleanup_claims (dispatch_id, claim_tick, identity, enrollment)
        VALUES (target, context.tick, context.identity, enrollment);
    RETURN jsonb_build_object('status', 'claimed', 'claim_tick', context.tick, 'identity', context.identity);
END
$$;

CREATE FUNCTION tc_native.close_retired_csv_cleanup(target integer, evidence jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    context record;
    previous_claim tc_native.report_csv_cleanup_claims;
    result tc_native.report_csv_cleanup_closures;
    absent_backend jsonb;
    native_response jsonb;
BEGIN
    SELECT * INTO STRICT context FROM tc_native.lock_retired_csv_cleanup_context(target);
    SELECT * INTO STRICT previous_claim FROM tc_native.report_csv_cleanup_claims WHERE dispatch_id = target;
    IF previous_claim.identity IS DISTINCT FROM context.identity OR previous_claim.claim_tick > context.tick THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'The cleanup closure requires its immutable enrolled claim';
    END IF;

    absent_backend := (previous_claim.enrollment -> 'backend')
        || jsonb_build_object('exact_key_backing_files', 0, 'enrolled_version_absent', true);
    native_response := evidence -> 'cleanup_response';
    IF evidence -> 'project' IS DISTINCT FROM previous_claim.enrollment -> 'project'
       OR evidence -> 'receipt_sha256' IS NOT DISTINCT FROM previous_claim.enrollment -> 'receipt_sha256'
       OR coalesce(evidence ->> 'receipt_sha256', '') !~ '^sha256:[a-f0-9]{64}$'
       OR jsonb_typeof(native_response -> 'status') IS DISTINCT FROM 'number'
       OR coalesce(native_response ->> 'status', '') !~ '^2[0-9]{2}$'
       OR coalesce(native_response ->> 'response_sha256', '') !~ '^sha256:[a-f0-9]{64}$'
       OR native_response IS DISTINCT FROM jsonb_build_object('status', native_response -> 'status',
           'response_sha256', native_response -> 'response_sha256')
       OR evidence IS DISTINCT FROM jsonb_build_object('project', evidence -> 'project', 'receipt_sha256', evidence -> 'receipt_sha256',
           'cleanup_response', native_response, 'backend', absent_backend) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'Cleanup requires the actual success and independent exact backing absence';
    END IF;

    IF EXISTS (SELECT FROM storage.objects object
        WHERE (object.bucket_id = 'tc-native-private' AND object.name = context.identity ->> 'name')
           OR object.id::text = context.identity ->> 'object_id') THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'The retired upload still has a catalog entry';
    END IF;

    SELECT * INTO result FROM tc_native.report_csv_cleanup_closures WHERE dispatch_id = target;
    IF FOUND THEN
        IF result.evidence IS DISTINCT FROM evidence THEN
            RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'A cleanup retry cannot replace the original closure';
        END IF;
    ELSE
        INSERT INTO tc_native.report_csv_cleanup_closures (dispatch_id, closure_tick, evidence)
            VALUES (target, context.tick, evidence) RETURNING * INTO result;
    END IF;
    RETURN jsonb_build_object('status', 'closed', 'claim_tick', previous_claim.claim_tick, 'identity', previous_claim.identity,
        'closure_tick', result.closure_tick, 'evidence', result.evidence);
END
$$;

-- Future integration must enroll the trusted acknowledger explicitly. Existing roles gain no privilege here.
REVOKE ALL ON FUNCTION tc_native.lock_retired_csv_cleanup_context(integer),
    tc_native.claim_retired_csv_cleanup(integer, jsonb), tc_native.close_retired_csv_cleanup(integer, jsonb)
    FROM PUBLIC, anon, authenticated, service_role, tc_native_control;
