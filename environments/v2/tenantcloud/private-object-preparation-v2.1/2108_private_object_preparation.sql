-- Prospective Gate 2. Apply only after the private render queue and Storage migrations.
CREATE ROLE tc_prepared_csv_uploader NOLOGIN NOINHERIT;
GRANT tc_prepared_csv_uploader TO supabase_storage_admin;
GRANT USAGE ON SCHEMA tc_native, storage TO tc_prepared_csv_uploader;
GRANT SELECT ON storage.buckets TO tc_prepared_csv_uploader;
GRANT SELECT, INSERT ON storage.objects TO tc_prepared_csv_uploader;

CREATE TABLE tc_native.report_csv_preparations (
    dispatch_id integer PRIMARY KEY REFERENCES tc_native.report_render_inbox (dispatch_id),
    job_id text NOT NULL,
    generation bigint NOT NULL,
    attempt integer NOT NULL CHECK (attempt BETWEEN 1 AND 3),
    owner_id uuid NOT NULL,
    organization_id text NOT NULL,
    scope_revision bigint NOT NULL,
    scope_digest text NOT NULL,
    request_digest text NOT NULL,
    result_digest text NOT NULL,
    report_digest text NOT NULL CHECK (report_digest ~ '^sha256:[a-f0-9]{64}$'),
    content_digest text NOT NULL CHECK (content_digest ~ '^sha256:[a-f0-9]{64}$'),
    content_length integer NOT NULL CHECK (content_length BETWEEN 1 AND 1048576),
    admission_nonce bytea UNIQUE NOT NULL CHECK (octet_length(admission_nonce) = 32),
    object_name text GENERATED ALWAYS AS
        ('tenantcloud-preparation-v21/' || dispatch_id::text || '/' || generation::text || '.csv') STORED UNIQUE,
    UNIQUE (job_id, generation),
    FOREIGN KEY (job_id, generation) REFERENCES tc_native.report_render_handoffs (job_id, generation)
);

CREATE TABLE tc_native.report_csv_admissions (
    dispatch_id integer PRIMARY KEY REFERENCES tc_native.report_csv_preparations (dispatch_id),
    storage_object_id uuid UNIQUE NOT NULL,
    storage_version text NOT NULL CHECK (length(storage_version) BETWEEN 1 AND 256)
);
REVOKE ALL ON tc_native.report_csv_preparations, tc_native.report_csv_admissions
    FROM PUBLIC, anon, authenticated, service_role, tc_native_control, tc_prepared_csv_uploader;

CREATE FUNCTION tc_native.csv_preparation_namespace(bucket text, object_key text)
RETURNS boolean LANGUAGE sql IMMUTABLE SET search_path = pg_catalog AS $$
    SELECT bucket = 'tc-native-private' AND (object_key = 'tenantcloud-preparation-v21'
        OR starts_with(object_key, 'tenantcloud-preparation-v21/'))
$$;

CREATE FUNCTION tc_native.csv_preparation_binding(prepared tc_native.report_csv_preparations)
RETURNS jsonb LANGUAGE sql STABLE SET search_path = pg_catalog AS $$
    SELECT jsonb_build_object('bucket','tc-native-private','name',($1).object_name,
        'dispatch_id',($1).dispatch_id,'job_id',($1).job_id,'generation',($1).generation,
        'attempt',($1).attempt,'owner_id',($1).owner_id,'organization_id',($1).organization_id,
        'scope_revision',($1).scope_revision,'scope_digest',($1).scope_digest,
        'request_digest',($1).request_digest,'result_digest',($1).result_digest,'report_digest',($1).report_digest,
        'content_digest',($1).content_digest,'content_length',($1).content_length,
        'nonce',encode(($1).admission_nonce,'hex'))
$$;

-- This lock order is shared with the controller: clock, job, handoff, then preparation.
-- Outbox and inbox inputs are immutable and keep their own original digests.
CREATE FUNCTION tc_native.lock_csv_preparation_context(target integer, actor uuid)
RETURNS tc_native.report_render_outbox LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    pending tc_native.report_render_outbox;
    job tc_native.report_jobs;
    handoff tc_native.report_render_handoffs;
    current_tick integer;
    allowed jsonb;
BEGIN
    SELECT * INTO STRICT pending FROM tc_native.report_render_outbox WHERE dispatch_id=target;
    SELECT tick INTO STRICT current_tick FROM tc_native.platform WHERE singleton FOR UPDATE;
    SELECT * INTO STRICT job FROM tc_native.report_jobs WHERE job_id=pending.job_id FOR UPDATE;
    SELECT * INTO STRICT handoff FROM tc_native.report_render_handoffs
      WHERE job_id=pending.job_id AND generation=pending.generation FOR UPDATE;

    IF actor IS DISTINCT FROM pending.owner_id OR job.owner IS DISTINCT FROM pending.owner_id
       OR job.org_id IS DISTINCT FROM pending.organization_id
       OR job.scope->>'organization_id' IS DISTINCT FROM pending.organization_id
       OR job.scope->>'representation' IS DISTINCT FROM 'rows_and_csv'
       OR job.scope IS DISTINCT FROM (convert_from(pending.request_body,'UTF8')::jsonb->'scope')
       OR job.state IS DISTINCT FROM 'running' OR job.attempts IS DISTINCT FROM pending.attempt
       OR job.lease_generation IS DISTINCT FROM pending.generation OR job.lease_tick IS NULL
       OR current_tick < job.lease_tick OR current_tick >= job.lease_tick + 3
       OR job.lease_request_digest IS DISTINCT FROM pending.scope_digest
       OR (job.scope->>'profile_revision')::bigint IS DISTINCT FROM pending.scope_revision
       OR handoff.attempt IS DISTINCT FROM pending.attempt OR handoff.lease_tick IS DISTINCT FROM job.lease_tick
       OR handoff.scope_revision IS DISTINCT FROM pending.scope_revision OR handoff.scope_digest IS DISTINCT FROM pending.scope_digest
       OR handoff.request_digest IS DISTINCT FROM pending.request_digest OR handoff.claimed_tick IS NULL
       OR handoff.retired_tick IS NOT NULL OR handoff.outcome IS NOT NULL THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='CSV preparation requires the exact authorized active render lease';
    END IF;

    allowed := tc_native.report_authority(actor,pending.organization_id,job.scope->>'profile_id',pending.scope_revision,
        (job.scope->>'period_start')::timestamptz,(job.scope->>'period_end')::timestamptz,'rows_and_csv',job.job_id);
    IF ((allowed->'departments') @> (job.scope->'department_ids')) IS DISTINCT FROM true THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='CSV preparation requires current report authority';
    END IF;
    RETURN pending;
END
$$;

CREATE FUNCTION tc_native.prepare_private_csv(target integer, actor uuid, rendered text, report_hash text,
    content_hash text, byte_count integer, nonce bytea) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    pending tc_native.report_render_outbox;
    delivered tc_native.report_render_inbox;
    prepared tc_native.report_csv_preparations;
    result_record jsonb;
BEGIN
    pending := tc_native.lock_csv_preparation_context(target,actor);
    SELECT * INTO STRICT delivered FROM tc_native.report_render_inbox WHERE dispatch_id=pending.dispatch_id;
    result_record := convert_from(delivered.result_body,'UTF8')::jsonb;
    IF delivered.result_digest IS DISTINCT FROM rendered OR result_record->>'disposition' IS DISTINCT FROM 'rendered'
       OR result_record->'data'->>'report_digest' IS DISTINCT FROM report_hash
       OR result_record->'data'->'lease' IS DISTINCT FROM (convert_from(pending.request_body,'UTF8')::jsonb->'lease') THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='CSV preparation requires the exact stored rendered result';
    END IF;

    INSERT INTO tc_native.report_csv_preparations (dispatch_id,job_id,generation,attempt,owner_id,organization_id,
        scope_revision,scope_digest,request_digest,result_digest,report_digest,content_digest,content_length,admission_nonce)
    VALUES (pending.dispatch_id,pending.job_id,pending.generation,pending.attempt,pending.owner_id,pending.organization_id,
        pending.scope_revision,pending.scope_digest,pending.request_digest,rendered,report_hash,content_hash,byte_count,nonce)
    ON CONFLICT (dispatch_id) DO NOTHING;

    SELECT * INTO STRICT prepared FROM tc_native.report_csv_preparations WHERE dispatch_id=target FOR UPDATE;
    IF (prepared.job_id,prepared.generation,prepared.attempt,prepared.owner_id,prepared.organization_id,
        prepared.scope_revision,prepared.scope_digest,prepared.request_digest,prepared.result_digest,
        prepared.report_digest,prepared.content_digest,prepared.content_length)
       IS DISTINCT FROM (pending.job_id,pending.generation,pending.attempt,pending.owner_id,pending.organization_id,
        pending.scope_revision,pending.scope_digest,pending.request_digest,rendered,report_hash,content_hash,byte_count) THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='The durable CSV preparation cannot change on retry';
    END IF;
    RETURN tc_native.csv_preparation_binding(prepared);
END
$$;

-- The signed private Storage operation only authorizes its exact prepared key.
CREATE FUNCTION tc_native.csv_preparation_matches_claim(object_key text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT EXISTS (
        SELECT FROM tc_native.report_csv_preparations prepared
        JOIN tc_native.report_jobs job ON job.job_id=prepared.job_id
        JOIN tc_native.report_render_handoffs handoff ON handoff.job_id=prepared.job_id AND handoff.generation=prepared.generation
        CROSS JOIN tc_native.platform p
        CROSS JOIN LATERAL tc_native.report_authority(prepared.owner_id,prepared.organization_id,job.scope->>'profile_id',
            prepared.scope_revision,(job.scope->>'period_start')::timestamptz,(job.scope->>'period_end')::timestamptz,
            'rows_and_csv',job.job_id) allowed(data)
        WHERE prepared.object_name=object_key AND (auth.jwt()->'tc_csv_preparation')=tc_native.csv_preparation_binding(prepared)
          AND job.owner=prepared.owner_id AND job.org_id=prepared.organization_id AND job.state='running'
          AND job.lease_generation=prepared.generation AND job.attempts=prepared.attempt
          AND job.lease_request_digest=prepared.scope_digest AND job.scope->>'representation'='rows_and_csv'
          AND job.lease_tick <= p.tick AND p.tick < job.lease_tick + 3
          AND handoff.retired_tick IS NULL AND handoff.outcome IS NULL
          AND (allowed.data->'departments') @> (job.scope->'department_ids')
    )
$$;

CREATE FUNCTION tc_native.private_csv_admission(target integer, actor uuid)
RETURNS TABLE (storage_object_id uuid, storage_version text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT admitted.storage_object_id, admitted.storage_version
      FROM tc_native.report_csv_admissions admitted JOIN tc_native.report_csv_preparations prepared USING (dispatch_id)
     WHERE prepared.dispatch_id=target AND prepared.owner_id=actor
$$;

REVOKE ALL ON FUNCTION tc_native.csv_preparation_binding(tc_native.report_csv_preparations),
    tc_native.lock_csv_preparation_context(integer,uuid), tc_native.prepare_private_csv(integer,uuid,text,text,text,integer,bytea),
    tc_native.csv_preparation_matches_claim(text), tc_native.private_csv_admission(integer,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.prepare_private_csv(integer,uuid,text,text,text,integer,bytea) TO tc_native_control;
GRANT EXECUTE ON FUNCTION tc_native.private_csv_admission(integer,uuid) TO tc_native_control;
GRANT EXECUTE ON FUNCTION tc_native.csv_preparation_matches_claim(text) TO tc_prepared_csv_uploader;

CREATE POLICY tc_csv_preparation_select_bucket ON storage.buckets FOR SELECT TO tc_prepared_csv_uploader
    USING (id='tc-native-private');
CREATE POLICY tc_csv_preparation_exact_bucket ON storage.buckets AS RESTRICTIVE FOR SELECT TO tc_prepared_csv_uploader
    USING (id='tc-native-private');
CREATE POLICY tc_csv_preparation_select ON storage.objects FOR SELECT TO tc_prepared_csv_uploader
    USING (bucket_id='tc-native-private' AND tc_native.csv_preparation_matches_claim(name));
CREATE POLICY tc_csv_preparation_exact_read ON storage.objects AS RESTRICTIVE FOR SELECT TO tc_prepared_csv_uploader
    USING (bucket_id='tc-native-private' AND tc_native.csv_preparation_matches_claim(name));
CREATE POLICY tc_csv_preparation_insert ON storage.objects FOR INSERT TO tc_prepared_csv_uploader
    WITH CHECK (bucket_id='tc-native-private' AND tc_native.csv_preparation_matches_claim(name));
CREATE POLICY tc_csv_preparation_exact_insert ON storage.objects AS RESTRICTIVE FOR INSERT TO tc_prepared_csv_uploader
    WITH CHECK (bucket_id='tc-native-private' AND tc_native.csv_preparation_matches_claim(name));
CREATE POLICY tc_csv_preparation_namespace_insert ON storage.objects AS RESTRICTIVE FOR INSERT TO PUBLIC
    WITH CHECK (current_user='tc_prepared_csv_uploader' OR NOT tc_native.csv_preparation_namespace(bucket_id,name));
CREATE POLICY tc_csv_preparation_ordinary_committed_read ON storage.objects AS RESTRICTIVE FOR SELECT TO authenticated
    USING (NOT tc_native.csv_preparation_namespace(bucket_id,name) OR tc_native.may_access_report(auth.uid(),name,false));

CREATE FUNCTION tc_native.fence_csv_preparation_insert() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    selected tc_native.report_csv_preparations;
    pending tc_native.report_render_outbox;
BEGIN
    IF session_user <> 'supabase_storage_admin' THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='Prepared CSV metadata requires the internal Storage session';
    END IF;
    SELECT * INTO STRICT selected FROM tc_native.report_csv_preparations WHERE object_name=NEW.name;
    pending := tc_native.lock_csv_preparation_context(selected.dispatch_id,selected.owner_id);
    SELECT * INTO STRICT selected FROM tc_native.report_csv_preparations WHERE dispatch_id=pending.dispatch_id FOR UPDATE;
    IF NEW.name IS DISTINCT FROM selected.object_name
       OR NEW.user_metadata IS DISTINCT FROM jsonb_build_object('tc_csv_preparation',tc_native.csv_preparation_binding(selected))
       OR NEW.metadata->'size' IS DISTINCT FROM to_jsonb(selected.content_length)
       OR NEW.metadata->>'mimetype' IS DISTINCT FROM 'text/csv'
       OR NEW.id IS NULL OR coalesce(NEW.version::text,'')='' THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='Persisted Storage metadata do not match the exact CSV preparation';
    END IF;
    INSERT INTO tc_native.report_csv_admissions (dispatch_id,storage_object_id,storage_version)
    VALUES (selected.dispatch_id,NEW.id,NEW.version::text);
    RETURN NULL;
END
$$;

-- The policy probe rolls back before this constraint runs. Any actual write must pass at commit.
CREATE CONSTRAINT TRIGGER tc_csv_preparation_at_persistence
AFTER INSERT ON storage.objects DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
WHEN (tc_native.csv_preparation_namespace(NEW.bucket_id,NEW.name))
EXECUTE FUNCTION tc_native.fence_csv_preparation_insert();

CREATE FUNCTION tc_native.refuse_csv_preparation_overwrite() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    RAISE EXCEPTION USING ERRCODE='23505', MESSAGE='Prepared CSV keys are create-only';
END
$$;
CREATE TRIGGER tc_csv_preparation_create_only BEFORE UPDATE ON storage.objects FOR EACH ROW
WHEN (tc_native.csv_preparation_namespace(OLD.bucket_id,OLD.name)
    OR tc_native.csv_preparation_namespace(NEW.bucket_id,NEW.name))
EXECUTE FUNCTION tc_native.refuse_csv_preparation_overwrite();

REVOKE ALL ON FUNCTION tc_native.fence_csv_preparation_insert(), tc_native.refuse_csv_preparation_overwrite() FROM PUBLIC;
