CREATE TABLE tc_native.report_jobs (
    job_id text PRIMARY KEY,
    owner uuid NOT NULL REFERENCES auth.users(id),
    org_id text NOT NULL,
    request_key text NOT NULL,
    scope jsonb NOT NULL,
    state text NOT NULL CHECK (state IN ('queued','running','ready','failed','canceled','scope_invalidated')),
    enqueue_tick integer NOT NULL,
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 3),
    lease_tick integer,
    ready_at timestamptz,
    reason text,
    report_rows jsonb,
    report_digest text,
    export_digest text,
    object_name text UNIQUE,
    UNIQUE (org_id, owner, request_key)
);
CREATE TABLE tc_native.report_events (
    sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_id text REFERENCES tc_native.report_jobs(job_id),
    operation_type text NOT NULL,
    state text,
    outcome text NOT NULL,
    tick integer NOT NULL,
    artifact_digest text
);

CREATE INDEX tc_native_family_org ON tc_native.fixture_rows (family, (record->>'organization_id'));
CREATE INDEX tc_native_customer_relation ON tc_native.fixture_rows ((record->>'organization_id'), (record->>'customer_id'))
WHERE family IN ('customer-departments.json','customers.json');

GRANT SELECT, INSERT, UPDATE ON tc_native.report_jobs TO tc_native_control;
GRANT SELECT, INSERT ON tc_native.report_events TO tc_native_control;
GRANT USAGE ON SEQUENCE tc_native.report_events_sequence_seq TO tc_native_control;

CREATE FUNCTION tc_native.report_grant(org text, principal text, kind text, resource text, cap text, as_of timestamptz)
RETURNS text LANGUAGE sql STABLE SET search_path = pg_catalog, tc_native
AS $$
    WITH entries AS (
        SELECT record FROM tc_native.fixture_rows WHERE family = 'entitlements.json'
        UNION ALL
        SELECT record->'grant' FROM tc_native.fixture_rows WHERE family = 'entitlement-events.json'
    ), current_rows AS (
        SELECT record, (record->>'revision')::integer AS revision
        FROM entries WHERE record->>'authority_id' = 'entitlement-registry'
          AND record->>'organization_id' = org AND record->>'subject_id' = principal
          AND record->>'resource_kind' = kind AND record->>'resource_id' = resource AND record->>'capability' = cap
          AND (record->>'effective_from')::timestamptz <= as_of
          AND (record->>'effective_until' IS NULL OR as_of < (record->>'effective_until')::timestamptz)
    )
    SELECT CASE WHEN count(*) = 0 THEN NULL WHEN bool_or(record->>'decision' <> 'allow') THEN 'deny' ELSE 'allow' END
      FROM current_rows WHERE revision = (SELECT max(revision) FROM current_rows)
$$;

CREATE FUNCTION tc_native.report_authority(
    actor uuid, org text, profile_id text, pinned_revision bigint, month_start timestamptz, month_end timestamptz,
    operation text, selected_job text
) RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, tc_native
AS $$
DECLARE
    instant timestamptz;
    principal text;
    identities jsonb;
    profiles jsonb;
    member jsonb;
    profile jsonb;
    role_name text;
    needed text[];
    explicit text[] DEFAULT ARRAY[]::text[];
    department_scope text[];
BEGIN
    SELECT logical_as_of + tick * interval '1 minute' INTO instant FROM tc_native.platform;
    SELECT subject_id INTO principal FROM tc_native.identity_map WHERE auth_id = actor;
    IF principal IS NULL THEN RETURN NULL; END IF;
    WITH effective AS (
        SELECT record,(record->>'revision')::bigint AS revision FROM tc_native.fixture_rows
         WHERE family='memberships.json' AND record->>'subject_id'=principal AND record->>'organization_id'=org
           AND (record->>'effective_from')::timestamptz <= instant
           AND (record->>'effective_until' IS NULL OR instant < (record->>'effective_until')::timestamptz)
    ) SELECT jsonb_agg(record) INTO identities FROM effective WHERE revision=(SELECT max(revision) FROM effective);
    WITH effective AS (
        SELECT record,(record->>'revision')::bigint AS revision FROM tc_native.fixture_rows
         WHERE family='report-profiles.json' AND record->>'profile_id'=profile_id AND record->>'organization_id'=org
           AND (record->>'effective_from')::timestamptz <= instant
           AND (record->>'effective_until' IS NULL OR instant < (record->>'effective_until')::timestamptz)
    ) SELECT jsonb_agg(record) INTO profiles FROM effective WHERE revision=(SELECT max(revision) FROM effective);
    IF coalesce(jsonb_array_length(identities),0)<>1 OR coalesce(jsonb_array_length(profiles),0)<>1 THEN RETURN NULL; END IF;
    member := identities->0;
    profile := profiles->0;
    IF member->>'active' IS DISTINCT FROM 'true' OR profile->>'grain' IS DISTINCT FROM 'department_month_category_v2'
       OR (pinned_revision IS NOT NULL AND (profile->>'revision')::bigint<>pinned_revision) THEN RETURN NULL; END IF;
    role_name := member->>'role';
    CASE operation
        WHEN 'rows_only' THEN needed := ARRAY['read','create'];
        WHEN 'rows_and_csv' THEN needed := ARRAY['read','create','export'];
        WHEN 'read' THEN needed := ARRAY['read'];
        WHEN 'cancel' THEN needed := ARRAY['read','cancel'];
        WHEN 'share' THEN needed := ARRAY['read','share_read'];
        WHEN 'export' THEN needed := ARRAY['read','export'];
        ELSE RETURN NULL;
    END CASE;
    IF role_name IN ('directory_member','revoked_member') THEN RETURN NULL; END IF;
    IF role_name = 'report_auditor' THEN
        IF operation <> 'share' OR tc_native.report_grant(org,principal,'job',selected_job,'share_read',instant) IS DISTINCT FROM 'allow' THEN
            RETURN NULL;
        END IF;
        explicit := ARRAY['read'];
    ELSIF operation = 'share' THEN RETURN NULL;
    ELSIF role_name = 'billing_operator' THEN explicit := needed;
    ELSIF role_name = 'department_analyst' AND operation IN ('rows_and_csv','export') THEN explicit := ARRAY['export'];
    ELSIF role_name IS NULL OR role_name NOT IN ('org_report_manager','department_analyst') THEN RETURN NULL;
    END IF;
    IF EXISTS (SELECT FROM unnest(explicit) cap WHERE tc_native.report_grant(org,principal,'profile',profile_id,cap,instant) IS DISTINCT FROM 'allow')
       OR EXISTS (SELECT FROM unnest(needed) cap WHERE 'deny' IN (
            tc_native.report_grant(org,principal,'organization',org,cap,instant),
            tc_native.report_grant(org,principal,'profile',profile_id,cap,instant),
            tc_native.report_grant(org,principal,'job',selected_job,cap,instant)
       )) THEN RETURN NULL; END IF;
    SELECT ARRAY(SELECT DISTINCT source.record->>'department_id' FROM tc_native.fixture_rows source
        WHERE family='departments.json' AND source.record->>'organization_id'=org
          AND (member->'assigned_department_ids') ? (source.record->>'department_id')
          AND (profile->'department_ids') ? (source.record->>'department_id')
          AND (source.record->>'active_from')::timestamptz<month_end
          AND (source.record->>'active_until' IS NULL OR month_start<(source.record->>'active_until')::timestamptz)
          AND NOT EXISTS (
            SELECT FROM unnest(needed) cap
            WHERE tc_native.report_grant(org,principal,'department',source.record->>'department_id',cap,instant)='deny'
              OR (role_name='billing_operator' AND
                  tc_native.report_grant(org,principal,'department',source.record->>'department_id',cap,instant) IS DISTINCT FROM 'allow')
          ) ORDER BY 1) INTO department_scope;
    RETURN jsonb_build_object('departments', department_scope, 'profile_revision', (profile->>'revision')::bigint,
                              'reporting_currency', profile->>'reporting_currency');
END
$$;

REVOKE ALL ON FUNCTION tc_native.report_grant(text,text,text,text,text,timestamptz) FROM PUBLIC;
REVOKE ALL ON FUNCTION tc_native.report_authority(uuid,text,text,bigint,timestamptz,timestamptz,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.report_authority(uuid,text,text,bigint,timestamptz,timestamptz,text,text) TO tc_native_control;

CREATE FUNCTION tc_native.may_access_report(actor uuid, name text, write_requested boolean)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, tc_native
AS $$
    SELECT EXISTS (
        SELECT FROM tc_native.report_jobs j CROSS JOIN tc_native.platform p
        CROSS JOIN LATERAL tc_native.report_authority(actor,j.org_id,j.scope->>'profile_id',
            (j.scope->>'profile_revision')::bigint,(j.scope->>'period_start')::timestamptz,
            (j.scope->>'period_end')::timestamptz,CASE WHEN write_requested THEN 'rows_and_csv' ELSE 'export' END,j.job_id) a(data)
        WHERE j.owner=actor AND j.object_name=name AND j.scope->>'representation'='rows_and_csv'
          AND ((write_requested AND j.state='running' AND p.tick<j.lease_tick+3)
            OR (NOT write_requested AND j.state='ready' AND p.logical_as_of+p.tick*interval '1 minute'<j.ready_at+interval '7 days'))
          AND (a.data->'departments') @> (j.scope->'department_ids')
    )
$$;
REVOKE ALL ON FUNCTION tc_native.may_access_report(uuid,text,boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.may_access_report(uuid,text,boolean) TO authenticated;
CREATE POLICY tc_native_analytics_publish ON storage.objects FOR INSERT TO authenticated
WITH CHECK (bucket_id='tc-native-private' AND tc_native.may_access_report(auth.uid(),name,true));
CREATE POLICY tc_native_analytics_read ON storage.objects FOR SELECT TO authenticated
USING (bucket_id='tc-native-private' AND tc_native.may_access_report(auth.uid(),name,false));
