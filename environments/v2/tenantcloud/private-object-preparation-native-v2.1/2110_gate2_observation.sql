-- Protected diagnostic views alongside the unchanged ordinary Storage projection.
CREATE TABLE tc_native.gate2_observations (
    request_key text PRIMARY KEY CHECK (request_key IN ('stable-primary-full','stable-primary-empty','stable-alternate-tenant')),
    dispatch_id integer UNIQUE NOT NULL REFERENCES tc_native.report_csv_preparations (dispatch_id),
    receipt jsonb NOT NULL
);
REVOKE ALL ON tc_native.gate2_observations FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT ON tc_native.gate2_observations TO tc_native_control;

CREATE FUNCTION tc_native.gate2_exact_catalog(target integer, actor uuid) RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
    SELECT jsonb_build_object('id',object.id,'version',object.version,'name',object.name,'bucket_id',object.bucket_id,
           'metadata',object.metadata,'user_metadata',object.user_metadata)
      FROM tc_native.report_csv_preparations prepared
      JOIN storage.objects object ON object.bucket_id='tc-native-private' AND object.name=prepared.object_name
     WHERE prepared.dispatch_id=target AND prepared.owner_id=actor
$$;
REVOKE ALL ON FUNCTION tc_native.gate2_exact_catalog(integer,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.gate2_exact_catalog(integer,uuid) TO tc_native_control;

CREATE FUNCTION tc_native.gate2_catalog_closure() RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
    SELECT jsonb_build_object(
        'prepared', (SELECT coalesce(jsonb_agg(jsonb_build_object('dispatch',prepared.dispatch_id,'job',prepared.job_id,
             'name',prepared.object_name,'generation',prepared.generation,'attempt',prepared.attempt,
             'key',job.request_key,'ordinary_pointer',job.object_name,'state',job.state,'report_digest',prepared.report_digest,
             'content_digest',prepared.content_digest,'length',prepared.content_length) ORDER BY prepared.dispatch_id),'[]'::jsonb)
          FROM tc_native.report_csv_preparations prepared JOIN tc_native.report_jobs job ON job.job_id=prepared.job_id),
        'catalog', (SELECT coalesce(jsonb_agg(jsonb_build_object('name',object.name,'id',object.id,'version',object.version,
             'size',object.metadata->'size','content_digest',object.user_metadata->'tc_csv_preparation'->>'content_digest')
             ORDER BY object.name),'[]'::jsonb) FROM storage.objects object
             WHERE tc_native.csv_preparation_namespace(object.bucket_id,object.name)),
        'admissions', (SELECT coalesce(jsonb_agg(jsonb_build_object('dispatch',dispatch_id,'id',storage_object_id,
             'version',storage_version) ORDER BY dispatch_id),'[]'::jsonb) FROM tc_native.report_csv_admissions),
        'observations', (SELECT coalesce(jsonb_object_agg(request_key,receipt),'{}'::jsonb) FROM tc_native.gate2_observations))
$$;
REVOKE ALL ON FUNCTION tc_native.gate2_catalog_closure() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tc_native.gate2_catalog_closure() TO tc_native_control;
