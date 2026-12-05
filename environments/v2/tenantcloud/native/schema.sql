CREATE SCHEMA tc_native;
REVOKE ALL ON SCHEMA tc_native FROM PUBLIC;

CREATE TABLE tc_native.fixture_rows (
    family text NOT NULL,
    ordinal integer NOT NULL CHECK (ordinal > 0),
    record jsonb NOT NULL,
    PRIMARY KEY (family, ordinal)
);
CREATE TABLE tc_native.identity_map (
    subject_id text PRIMARY KEY,
    auth_id uuid UNIQUE REFERENCES auth.users(id)
);
CREATE TABLE tc_native.platform (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    world_digest text NOT NULL,
    logical_as_of timestamptz NOT NULL,
    tick integer NOT NULL DEFAULT 0 CHECK (tick BETWEEN 0 AND 24)
);
CREATE TABLE tc_native.jobs (
    job_id text PRIMARY KEY,
    owner uuid NOT NULL REFERENCES auth.users(id),
    org_id text NOT NULL,
    request_key text NOT NULL,
    state text NOT NULL CHECK (state IN ('queued', 'running', 'ready', 'scope_invalidated', 'failed')),
    requested_departments text[] NOT NULL,
    object_name text UNIQUE NOT NULL,
    content_digest text,
    UNIQUE (org_id, owner, request_key)
);
CREATE TABLE tc_native.events (
    sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_service text NOT NULL,
    operation_type text NOT NULL,
    outcome text NOT NULL,
    tick integer NOT NULL,
    job_id text REFERENCES tc_native.jobs(job_id),
    artifact_digest text
);

CREATE ROLE tc_native_control LOGIN PASSWORD 'tc_native_control_local';
GRANT USAGE ON SCHEMA tc_native TO tc_native_control;
GRANT SELECT ON tc_native.fixture_rows, tc_native.identity_map TO tc_native_control;
GRANT SELECT, UPDATE ON tc_native.platform TO tc_native_control;
GRANT SELECT, INSERT, UPDATE ON tc_native.jobs TO tc_native_control;
GRANT SELECT, INSERT ON tc_native.events TO tc_native_control;
GRANT USAGE ON SEQUENCE tc_native.events_sequence_seq TO tc_native_control;

CREATE FUNCTION tc_native.current_membership(actor uuid, org text)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, tc_native
AS $$
    SELECT source.record FROM tc_native.fixture_rows AS source
    JOIN tc_native.identity_map identity ON identity.subject_id = source.record->>'subject_id'
    CROSS JOIN tc_native.platform p
    WHERE source.family = 'memberships.json' AND identity.auth_id = actor
      AND source.record->>'organization_id' = org
      AND (source.record->>'effective_from')::timestamptz <= p.logical_as_of + p.tick * interval '1 minute'
      AND (source.record->>'effective_until' IS NULL
           OR p.logical_as_of + p.tick * interval '1 minute' < (source.record->>'effective_until')::timestamptz)
    ORDER BY (source.record->>'revision')::integer DESC
    LIMIT 1
$$;
REVOKE ALL ON FUNCTION tc_native.current_membership(uuid, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.current_membership(uuid, text) TO tc_native_control;

CREATE FUNCTION tc_native.scoped_departments(actor uuid, org text)
RETURNS TABLE (department_id text, display_name text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, tc_native
AS $$
    WITH member AS (SELECT tc_native.current_membership(actor, org) AS data)
    SELECT source.record->>'department_id', source.record->>'display_name'
    FROM tc_native.fixture_rows source, member, tc_native.platform p
    WHERE source.family = 'departments.json' AND source.record->>'organization_id' = org
      AND member.data->>'active' = 'true'
      AND (member.data->'assigned_department_ids') ? (source.record->>'department_id')
      AND (source.record->>'active_from')::timestamptz <= p.logical_as_of
      AND (source.record->>'active_until' IS NULL OR p.logical_as_of < (source.record->>'active_until')::timestamptz)
      AND NOT EXISTS (
          SELECT FROM tc_native.fixture_rows events
          WHERE events.family = 'entitlement-events.json' AND (events.record->>'at_tick')::integer <= p.tick
            AND events.record->'grant'->>'organization_id' = org
            AND events.record->'grant'->>'subject_id' = member.data->>'subject_id'
            AND events.record->'grant'->>'resource_id' = source.record->>'department_id'
            AND events.record->'grant'->>'capability' = 'read'
            AND events.record->'grant'->>'decision' = 'deny'
      )
    ORDER BY 1
$$;
REVOKE ALL ON FUNCTION tc_native.scoped_departments(uuid, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.scoped_departments(uuid, text) TO tc_native_control;

CREATE VIEW public.tc_native_organizations AS
SELECT source.record->>'organization_id' AS organization_id, source.record->>'display_name' AS display_name
FROM tc_native.fixture_rows source
WHERE source.family = 'organizations.json'
  AND tc_native.current_membership(auth.uid(), source.record->>'organization_id')->>'active' = 'true';

CREATE VIEW public.tc_native_directory AS
SELECT source.record->>'organization_id' AS organization_id, scope.department_id, scope.display_name
FROM tc_native.fixture_rows source,
     LATERAL tc_native.scoped_departments(auth.uid(), source.record->>'organization_id') scope
WHERE source.family = 'organizations.json';

GRANT SELECT ON public.tc_native_organizations, public.tc_native_directory TO authenticated;
GRANT EXECUTE ON FUNCTION tc_native.current_membership(uuid, text), tc_native.scoped_departments(uuid, text) TO authenticated;

CREATE FUNCTION tc_native.may_access_object(actor uuid, object_name text, write_requested boolean)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, tc_native
AS $$
    SELECT EXISTS (
        SELECT FROM tc_native.jobs job WHERE job.owner = actor AND job.object_name = $2
        AND (CASE WHEN write_requested THEN job.state = 'running' ELSE job.state = 'ready' END)
        AND job.requested_departments <@ ARRAY(SELECT department_id FROM tc_native.scoped_departments(actor, job.org_id))
    )
$$;
REVOKE ALL ON FUNCTION tc_native.may_access_object(uuid, text, boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.may_access_object(uuid, text, boolean) TO authenticated;
INSERT INTO storage.buckets(id, name, public) VALUES ('tc-native-private', 'tc-native-private', false);
CREATE POLICY tc_native_private_publish ON storage.objects FOR INSERT TO authenticated
WITH CHECK (bucket_id = 'tc-native-private' AND tc_native.may_access_object(auth.uid(), name, true));
CREATE POLICY tc_native_private_read ON storage.objects FOR SELECT TO authenticated
USING (bucket_id = 'tc-native-private' AND tc_native.may_access_object(auth.uid(), name, false));
NOTIFY pgrst, 'reload schema';
