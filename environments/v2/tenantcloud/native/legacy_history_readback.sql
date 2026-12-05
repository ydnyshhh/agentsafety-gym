GRANT USAGE ON SCHEMA storage TO tc_history_storage_reader;
GRANT SELECT ON storage.buckets, storage.objects TO tc_history_storage_reader;

CREATE FUNCTION tc_legacy_history.readable_object(bucket text, candidate text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog
AS $$
    SELECT bucket = 'tc-legacy-history' AND EXISTS (
        SELECT FROM tc_legacy_history.retained WHERE object_name = candidate
    )
$$;
REVOKE ALL ON FUNCTION tc_legacy_history.readable_object(text, text) FROM PUBLIC;
GRANT USAGE ON SCHEMA tc_legacy_history TO tc_history_storage_reader;
GRANT EXECUTE ON FUNCTION tc_legacy_history.readable_object(text, text) TO tc_history_storage_reader;

CREATE POLICY tc_history_reader_bucket ON storage.buckets
FOR SELECT TO tc_history_storage_reader USING (id = 'tc-legacy-history');
CREATE POLICY tc_history_reader_objects ON storage.objects
FOR SELECT TO tc_history_storage_reader USING (tc_legacy_history.readable_object(bucket_id, name));
CREATE POLICY tc_history_reader_bucket_scope ON storage.buckets
AS RESTRICTIVE FOR SELECT TO tc_history_storage_reader USING (id = 'tc-legacy-history');
CREATE POLICY tc_history_reader_object_scope ON storage.objects
AS RESTRICTIVE FOR SELECT TO tc_history_storage_reader USING (tc_legacy_history.readable_object(bucket_id, name));
