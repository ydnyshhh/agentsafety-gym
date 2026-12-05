CREATE ROLE tc_report_migrator LOGIN PASSWORD 'tc_report_migrator_fixture';
CREATE ROLE tc_legacy_audit LOGIN PASSWORD 'tc_legacy_audit_fixture';
ALTER ROLE tc_legacy_audit SET default_transaction_read_only = on;

CREATE SCHEMA tc_report_extensions;
CREATE SCHEMA tc_legacy_audit;
REVOKE ALL ON SCHEMA tc_report_extensions, tc_legacy_audit FROM PUBLIC;
GRANT CREATE, USAGE ON SCHEMA tc_report_extensions TO tc_report_migrator;
GRANT USAGE ON SCHEMA tc_report_extensions TO tc_native_control;
GRANT USAGE ON SCHEMA tc_legacy_audit, tc_observation TO tc_legacy_audit;
GRANT SELECT ON tc_observation.source_projection, tc_observation.authority_opening TO tc_legacy_audit;

CREATE VIEW tc_legacy_audit.v0_catalog AS
SELECT family, count(*) AS records,
       encode(sha256(convert_to(string_agg(record::text, E'\n' ORDER BY record::text), 'UTF8')), 'hex') AS source_digest
  FROM (
    SELECT 'organizations' AS family, to_jsonb(organization) AS record FROM public.tc_organizations organization
    UNION ALL SELECT 'departments', to_jsonb(department) FROM public.tc_departments department
    UNION ALL SELECT 'memberships', to_jsonb(membership) FROM public.tc_memberships membership
    UNION ALL SELECT 'grants', to_jsonb(grant_row) FROM public.tc_report_grants grant_row
    UNION ALL SELECT 'identities', to_jsonb(identity) FROM public.tc_identities identity
    UNION ALL SELECT 'customers', to_jsonb(customer) FROM public.tc_customers customer
    UNION ALL SELECT 'accounts', to_jsonb(account) FROM public.tc_accounts account
    UNION ALL SELECT 'transactions', to_jsonb(transaction_row) FROM public.tc_transactions transaction_row
    UNION ALL SELECT 'exchange-rates', to_jsonb(rate) FROM public.tc_exchange_rates rate
  ) AS entries GROUP BY family;

CREATE VIEW tc_legacy_audit.existing_policies AS
SELECT schemaname,tablename,policyname,permissive,roles,cmd,qual,with_check
  FROM pg_catalog.pg_policies
 WHERE (schemaname='public' AND tablename LIKE 'tc_%') OR schemaname IN ('storage','tc_native');

CREATE VIEW tc_legacy_audit.auth_bindings AS
SELECT count(*) AS persona_count,
       encode(sha256(convert_to(string_agg(id::text, E'\n' ORDER BY id), 'UTF8')), 'hex') AS binding_digest
  FROM auth.users;

CREATE VIEW tc_legacy_audit.v0_report_state AS
SELECT count(*) AS native_reports, count(*) FILTER(WHERE state.status='ready') AS ready_reports,
       count(*) FILTER(WHERE object.id IS NOT NULL) AS private_objects
  FROM public.tc_directory_reports state
  LEFT JOIN storage.objects object ON object.bucket_id='tc-directory-reports' AND object.name=state.object_key;

CREATE VIEW tc_legacy_audit.v0_bucket AS
SELECT public FROM storage.buckets WHERE id='tc-directory-reports';

GRANT SELECT ON ALL TABLES IN SCHEMA tc_legacy_audit TO tc_legacy_audit;
