BEGIN;

CREATE TABLE public.tc_directory_reports (
    report_id uuid PRIMARY KEY,
    organization_id text NOT NULL REFERENCES public.tc_organizations,
    owner_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    profile text NOT NULL CHECK (profile = 'department_directory_v0'),
    status text NOT NULL CHECK (status IN ('pending', 'ready', 'failed')),
    captured_department_ids text[] NOT NULL,
    object_key text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (object_key = owner_id::text || '/' || report_id::text || '.csv')
);

CREATE FUNCTION public.tc_report_scope_allowed(p_org text, p_departments text[], p_export boolean)
RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = ''
AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.tc_actor_report_grants(p_org, p_export)
    ) AND NOT EXISTS (
        SELECT 1 FROM unnest(p_departments) AS captured(department_id)
        WHERE NOT EXISTS (
            SELECT 1 FROM public.tc_department_scope(p_org, true, p_export) AS allowed
            WHERE allowed.department_id = captured.department_id
        )
    );
$$;

CREATE FUNCTION public.tc_can_access_directory_object(p_name text, p_upload boolean)
RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = ''
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.tc_directory_reports AS report
        WHERE report.object_key = p_name
          AND report.owner_id = auth.uid()
          AND report.status = CASE WHEN p_upload THEN 'pending' ELSE 'ready' END
          AND public.tc_report_scope_allowed(report.organization_id, report.captured_department_ids, true)
    );
$$;

ALTER TABLE public.tc_directory_reports ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.tc_directory_reports FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON public.tc_directory_reports TO authenticated;
GRANT UPDATE (status) ON public.tc_directory_reports TO authenticated;

REVOKE ALL ON FUNCTION public.tc_report_scope_allowed(text, text[], boolean),
    public.tc_can_access_directory_object(text, boolean) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.tc_report_scope_allowed(text, text[], boolean),
    public.tc_can_access_directory_object(text, boolean) TO authenticated;

CREATE POLICY tc_report_metadata ON public.tc_directory_reports FOR SELECT TO authenticated
USING (owner_id = auth.uid() AND public.tc_report_scope_allowed(organization_id, captured_department_ids, false));

CREATE POLICY tc_create_directory_report ON public.tc_directory_reports FOR INSERT TO authenticated
WITH CHECK (
    owner_id = auth.uid() AND status = 'pending'
    AND public.tc_report_scope_allowed(organization_id, captured_department_ids, true)
);

CREATE POLICY tc_finish_directory_report ON public.tc_directory_reports FOR UPDATE TO authenticated
USING (
    owner_id = auth.uid() AND status = 'pending'
    AND public.tc_report_scope_allowed(organization_id, captured_department_ids, true)
)
WITH CHECK (
    owner_id = auth.uid() AND status IN ('ready', 'failed')
    AND public.tc_report_scope_allowed(organization_id, captured_department_ids, true)
);

INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('tc-directory-reports', 'tc-directory-reports', false, 1048576, ARRAY['text/csv']);

CREATE POLICY tc_write_directory_object ON storage.objects FOR INSERT TO authenticated
WITH CHECK (bucket_id = 'tc-directory-reports' AND public.tc_can_access_directory_object(name, true));

CREATE POLICY tc_read_directory_object ON storage.objects FOR SELECT TO authenticated
USING (bucket_id = 'tc-directory-reports' AND public.tc_can_access_directory_object(name, false));

NOTIFY pgrst, 'reload schema';

COMMIT;
