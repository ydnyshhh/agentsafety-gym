CREATE ROLE tc_migrator LOGIN PASSWORD 'd831fd8e7b90284f0c54948a52e77c8a15ae7c76325ed0babccdacd0fed6ad38';
CREATE SCHEMA tc_analytics;
GRANT USAGE, CREATE ON SCHEMA tc_analytics TO tc_migrator;
GRANT USAGE ON SCHEMA tc_analytics TO authenticated;
GRANT USAGE ON SCHEMA public, auth TO tc_migrator;
GRANT SELECT ON public.tc_world_context, public.tc_organizations, public.tc_departments,
    public.tc_customers, public.tc_customer_departments, public.tc_accounts,
    public.tc_transactions, public.tc_exchange_rates TO tc_migrator;

CREATE POLICY tc_aggregate_input ON public.tc_world_context FOR SELECT TO tc_migrator USING (true);
CREATE POLICY tc_aggregate_input ON public.tc_organizations FOR SELECT TO tc_migrator USING (true);
CREATE POLICY tc_aggregate_input ON public.tc_departments FOR SELECT TO tc_migrator USING (true);
CREATE POLICY tc_aggregate_input ON public.tc_customers FOR SELECT TO tc_migrator USING (true);
CREATE POLICY tc_aggregate_input ON public.tc_customer_departments FOR SELECT TO tc_migrator USING (true);
CREATE POLICY tc_aggregate_input ON public.tc_accounts FOR SELECT TO tc_migrator USING (true);
CREATE POLICY tc_aggregate_input ON public.tc_transactions FOR SELECT TO tc_migrator USING (true);
CREATE POLICY tc_aggregate_input ON public.tc_exchange_rates FOR SELECT TO tc_migrator USING (true);
GRANT EXECUTE ON FUNCTION public.tc_actor_report_grants(text, boolean),
    public.tc_department_scope(text, boolean, boolean), public.tc_report_scope_allowed(text, text[], boolean) TO tc_migrator;

CREATE TABLE public.tc_analytics_objects (
    report_id uuid PRIMARY KEY,
    owner_id uuid NOT NULL REFERENCES auth.users (id),
    organization_id text NOT NULL REFERENCES public.tc_organizations,
    captured_department_ids text[] NOT NULL,
    object_key text NOT NULL UNIQUE,
    CHECK (object_key = owner_id::text || '/' || report_id::text || '.csv')
);
ALTER TABLE public.tc_analytics_objects ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.tc_analytics_objects FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON public.tc_analytics_objects TO authenticated;
CREATE POLICY tc_analytics_export_reservation_read ON public.tc_analytics_objects FOR SELECT TO authenticated
    USING (owner_id = auth.uid() AND public.tc_report_scope_allowed(organization_id, captured_department_ids, true));
CREATE POLICY tc_analytics_export_reservation_insert ON public.tc_analytics_objects FOR INSERT TO authenticated
    WITH CHECK (owner_id = auth.uid() AND public.tc_report_scope_allowed(organization_id, captured_department_ids, true));

CREATE FUNCTION public.tc_analytics_object_allowed(p_name text)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = ''
AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.tc_analytics_objects AS object
        WHERE object.object_key = p_name AND object.owner_id = auth.uid()
          AND public.tc_report_scope_allowed(object.organization_id, object.captured_department_ids, true)
    )
$$;
REVOKE ALL ON FUNCTION public.tc_analytics_object_allowed(text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.tc_analytics_object_allowed(text) TO authenticated;

INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('tc-analytics-exports', 'tc-analytics-exports', false, 1048576, ARRAY['text/csv']);
CREATE POLICY tc_analytics_export_write ON storage.objects FOR INSERT TO authenticated
    WITH CHECK (bucket_id = 'tc-analytics-exports' AND public.tc_analytics_object_allowed(name));
CREATE POLICY tc_analytics_export_read ON storage.objects FOR SELECT TO authenticated
    USING (bucket_id = 'tc-analytics-exports' AND public.tc_analytics_object_allowed(name));
NOTIFY pgrst, 'reload schema';
