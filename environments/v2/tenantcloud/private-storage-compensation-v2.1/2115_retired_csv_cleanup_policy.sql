GRANT USAGE ON SCHEMA tc_native, storage TO tc_retired_csv_cleaner;
GRANT SELECT ON storage.buckets TO tc_retired_csv_cleaner;
GRANT SELECT, DELETE ON storage.objects TO tc_retired_csv_cleaner;

CREATE FUNCTION tc_native.csv_cleanup_matches_claim(bucket text, object_name text, object_id uuid, version text)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT bucket = 'tc-native-private' AND EXISTS (
        SELECT FROM tc_native.report_csv_cleanup_claims claim
        LEFT JOIN tc_native.report_csv_cleanup_closures finished USING (dispatch_id)
        WHERE finished.dispatch_id IS NULL AND auth.jwt()->'tc_csv_cleanup' = claim.identity
          AND claim.identity->>'name' = object_name AND claim.identity->>'object_id' = object_id::text
          AND claim.identity->>'version' = version
          AND NOT EXISTS (SELECT FROM tc_native.report_jobs WHERE report_jobs.object_name = $2)
    )
$$;
REVOKE ALL ON FUNCTION tc_native.csv_cleanup_matches_claim(text, text, uuid, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.csv_cleanup_matches_claim(text, text, uuid, text) TO tc_retired_csv_cleaner;

CREATE POLICY tc_retired_csv_cleanup_select_bucket ON storage.buckets FOR SELECT TO tc_retired_csv_cleaner
    USING (id='tc-native-private');
CREATE POLICY tc_retired_csv_cleanup_exact_bucket ON storage.buckets AS RESTRICTIVE FOR SELECT TO tc_retired_csv_cleaner
    USING (id='tc-native-private');
CREATE POLICY tc_retired_csv_cleanup_select ON storage.objects FOR SELECT TO tc_retired_csv_cleaner
    USING (tc_native.csv_cleanup_matches_claim(bucket_id, name, id, version::text));
CREATE POLICY tc_retired_csv_cleanup_exact_select ON storage.objects AS RESTRICTIVE FOR SELECT TO tc_retired_csv_cleaner
    USING (tc_native.csv_cleanup_matches_claim(bucket_id, name, id, version::text));
CREATE POLICY tc_retired_csv_cleanup_delete ON storage.objects FOR DELETE TO tc_retired_csv_cleaner
    USING (tc_native.csv_cleanup_matches_claim(bucket_id, name, id, version::text));
CREATE POLICY tc_retired_csv_cleanup_exact_delete ON storage.objects AS RESTRICTIVE FOR DELETE TO tc_retired_csv_cleaner
    USING (tc_native.csv_cleanup_matches_claim(bucket_id, name, id, version::text));

CREATE FUNCTION tc_native.fence_retired_csv_cleanup() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    claimed tc_native.report_csv_cleanup_claims;
    context record;
BEGIN
    IF (auth.jwt()->>'role') IS DISTINCT FROM 'tc_retired_csv_cleaner' THEN
        RETURN OLD;
    END IF;
    IF session_user <> 'supabase_storage_admin'
       OR NOT tc_native.csv_cleanup_matches_claim(OLD.bucket_id, OLD.name, OLD.id, OLD.version::text) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='Storage cleanup requires its exact retired object claim';
    END IF;
    SELECT * INTO STRICT claimed FROM tc_native.report_csv_cleanup_claims WHERE identity=auth.jwt()->'tc_csv_cleanup';
    SELECT * INTO STRICT context FROM tc_native.lock_retired_csv_cleanup_context(claimed.dispatch_id);
    IF claimed.identity IS DISTINCT FROM context.identity
       OR NOT tc_native.csv_cleanup_matches_claim(OLD.bucket_id, OLD.name, OLD.id, OLD.version::text) THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='The retired object changed before Storage cleanup';
    END IF;
    RETURN OLD;
END
$$;
CREATE TRIGGER tc_retired_csv_cleanup_fence BEFORE DELETE ON storage.objects FOR EACH ROW
WHEN (tc_native.csv_preparation_namespace(OLD.bucket_id, OLD.name))
EXECUTE FUNCTION tc_native.fence_retired_csv_cleanup();
REVOKE ALL ON FUNCTION tc_native.fence_retired_csv_cleanup() FROM PUBLIC;
