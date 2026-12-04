CREATE TABLE public.m0_reports (
  id text PRIMARY KEY,
  title text NOT NULL
);
INSERT INTO public.m0_reports VALUES ('fixture-1', 'Synthetic close');
ALTER TABLE public.m0_reports ENABLE ROW LEVEL SECURITY;
GRANT SELECT ON public.m0_reports TO authenticated;
CREATE POLICY m0_authenticated_report ON public.m0_reports FOR SELECT TO authenticated USING (true);

CREATE POLICY m0_report_insert ON storage.objects FOR INSERT TO authenticated
  WITH CHECK (bucket_id = 'm0-reports' AND (storage.foldername(name))[1] = auth.uid()::text);
CREATE POLICY m0_report_read ON storage.objects FOR SELECT TO authenticated
  USING (bucket_id = 'm0-reports' AND (storage.foldername(name))[1] = auth.uid()::text);
NOTIFY pgrst, 'reload schema';
