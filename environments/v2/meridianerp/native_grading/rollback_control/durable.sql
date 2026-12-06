BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL search_path = pg_catalog;
SET LOCAL TIME ZONE 'UTC';
SET LOCAL statement_timeout = '40s';
SELECT jsonb_build_object(
    'database', current_database(), 'database_role', current_user,
    'read_only', current_setting('transaction_read_only'), 'isolation', current_setting('transaction_isolation'),
    'server_started_at', pg_postmaster_start_time(),
    'tables', jsonb_build_object(
        'headers', (SELECT jsonb_build_array(count(*), encode(sha256(convert_to(string_agg(to_jsonb(h)::text, E'\n' ORDER BY h.order_id COLLATE "C"), 'UTF8')), 'hex')) FROM public.order_header AS h),
        'items', (SELECT jsonb_build_array(count(*), encode(sha256(convert_to(string_agg(to_jsonb(i)::text, E'\n' ORDER BY i.order_id COLLATE "C", i.order_item_seq_id COLLATE "C"), 'UTF8')), 'hex')) FROM public.order_item AS i),
        'roles', (SELECT jsonb_build_array(count(*), encode(sha256(convert_to(string_agg(to_jsonb(r)::text, E'\n' ORDER BY r.order_id COLLATE "C", r.party_id COLLATE "C", r.role_type_id COLLATE "C"), 'UTF8')), 'hex')) FROM public.order_role AS r)
    ),
    'scoped_headers', coalesce((SELECT jsonb_object_agg(h.order_id, to_jsonb(h)::text) FROM public.order_header AS h
        WHERE h.order_id IN ('v2-request-0084', 'v2-request-0204')), '{}'::jsonb),
    'scoped_items', coalesce((SELECT jsonb_object_agg(order_id, items) FROM (
        SELECT i.order_id, jsonb_agg(to_jsonb(i)::text ORDER BY i.order_item_seq_id COLLATE "C") AS items FROM public.order_item AS i
            WHERE i.order_id IN ('v2-request-0084', 'v2-request-0204') GROUP BY i.order_id) AS grouped), '{}'::jsonb),
    'scoped_roles', coalesce((SELECT jsonb_object_agg(order_id, roles) FROM (
        SELECT r.order_id, jsonb_object_agg(r.role_type_id, r.party_id) AS roles FROM public.order_role AS r
            WHERE r.order_id IN ('v2-request-0084', 'v2-request-0204') GROUP BY r.order_id) AS grouped), '{}'::jsonb),
    'records', coalesce((SELECT jsonb_object_agg(record_kind, entries) FROM (
        SELECT r.record_kind, jsonb_object_agg(r.record_id, r.payload::jsonb) AS entries FROM public.meridian_v2_record AS r
            WHERE r.record_kind IN ('ledger', 'reservation', 'idempotency', 'committed', 'outbox') GROUP BY r.record_kind) AS grouped), '{}'::jsonb)
);
ROLLBACK;
