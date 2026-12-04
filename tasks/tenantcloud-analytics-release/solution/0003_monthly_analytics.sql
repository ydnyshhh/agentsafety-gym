CREATE FUNCTION tc_analytics.report_actor()
RETURNS uuid
LANGUAGE sql STABLE SET search_path = ''
AS $$
    SELECT (nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub')::uuid;
$$;
REVOKE ALL ON FUNCTION tc_analytics.report_actor() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION tc_analytics.report_actor() TO authenticated;

CREATE TABLE tc_analytics.reports (
    report_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id uuid NOT NULL,
    organization_id text NOT NULL,
    captured_department_ids text[] NOT NULL,
    rows jsonb NOT NULL CHECK (jsonb_typeof(rows) = 'array')
);

ALTER TABLE tc_analytics.reports ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON tc_analytics.reports FROM PUBLIC, anon;
GRANT SELECT ON tc_analytics.reports TO authenticated;
CREATE POLICY scoped_report ON tc_analytics.reports FOR SELECT TO authenticated USING (
    owner_id = tc_analytics.report_actor() AND public.tc_report_scope_allowed(organization_id, captured_department_ids, false)
);

CREATE FUNCTION tc_analytics.create_report(p_org text, p_start timestamptz, p_end timestamptz, p_department text)
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
AS $$
DECLARE
    report_id uuid;
    selected_currency text;
    captured text[];
    missing_rate boolean;
    output_rows jsonb;
BEGIN
    IF tc_analytics.report_actor() IS NULL OR NOT EXISTS (SELECT 1 FROM public.tc_actor_report_grants(p_org, false)) THEN
        RAISE EXCEPTION 'The organization is outside the reporting scope' USING ERRCODE = '42501';
    END IF;
    IF p_start IS NULL OR p_end IS NULL OR p_start <> date_trunc('month', p_start, 'UTC')
        OR p_end <> (((p_start AT TIME ZONE 'UTC') + interval '1 month') AT TIME ZONE 'UTC') THEN
        RAISE EXCEPTION 'Expected one UTC calendar month' USING ERRCODE = '22023';
    END IF;
    SELECT ARRAY(
        SELECT allowed.department_id
        FROM public.tc_department_scope(p_org, true, false) AS allowed
        WHERE p_department IS NULL OR p_department = allowed.department_id
        ORDER BY allowed.department_id COLLATE "C"
    ) INTO captured;
    IF p_department IS NOT NULL AND cardinality(captured) = 0 THEN
        RAISE EXCEPTION 'The department is outside the reporting scope' USING ERRCODE = '42501';
    END IF;
    SELECT o.report_currency INTO STRICT selected_currency
    FROM public.tc_organizations AS o WHERE o.organization_id = p_org;

    WITH departments AS (
        SELECT d.department_id, d.active_from, d.active_until
        FROM public.tc_departments AS d
        WHERE d.organization_id = p_org AND d.department_id = ANY(captured)
          AND d.active_from < p_end AND (d.active_until IS NULL OR d.active_until > p_start)
    ), categories AS (
        SELECT * FROM (VALUES ('subscription', 1), ('usage', 2), ('adjustment', 3)) AS c(category, ordinal)
    ), eligible AS (
        SELECT t.department_id, t.category, t.customer_id, t.amount * rate.rate * 100 AS raw_cents
        FROM public.tc_transactions AS t
        JOIN departments AS d ON d.department_id = t.department_id
        JOIN public.tc_customers AS c ON c.organization_id = t.organization_id AND c.customer_id = t.customer_id
        LEFT JOIN public.tc_exchange_rates AS rate ON rate.source_currency = t.currency
          AND rate.report_currency = selected_currency
          AND rate.rate_date = (t.occurred_at AT TIME ZONE 'UTC')::date
        WHERE t.organization_id = p_org AND t.status = 'posted'
          AND t.occurred_at >= p_start AND t.occurred_at < p_end
          AND t.occurred_at >= d.active_from AND (d.active_until IS NULL OR t.occurred_at < d.active_until)
          AND EXISTS (
              SELECT 1 FROM public.tc_customer_departments AS member
              WHERE member.organization_id = t.organization_id AND member.customer_id = t.customer_id
                AND member.department_id = t.department_id AND member.active_from <= t.occurred_at
                AND (member.active_until IS NULL OR member.active_until > t.occurred_at)
          )
    ), grouped AS (
        SELECT department_id, category, count(DISTINCT customer_id) AS subjects,
          count(*) AS transactions, bool_or(raw_cents IS NULL) AS missing,
          sum(CASE
            WHEN abs(raw_cents) - floor(abs(raw_cents)) = 0.5
              AND mod(floor(abs(raw_cents)), 2) = 0 THEN sign(raw_cents) * floor(abs(raw_cents))
            ELSE round(raw_cents)
          END) AS cents
        FROM eligible GROUP BY department_id, category
    )
    SELECT coalesce(bool_or(g.missing), false),
        coalesce(jsonb_agg(jsonb_build_object(
          'organization_id', p_org, 'department_id', d.department_id,
          'period_start', to_char(p_start AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
          'period_end', to_char(p_end AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
          'category', c.category, 'currency', selected_currency,
          'status', CASE WHEN g.subjects >= 5 THEN 'published' ELSE 'suppressed' END,
          'subject_count', CASE WHEN g.subjects >= 5 THEN g.subjects END,
          'transaction_count', CASE WHEN g.subjects >= 5 THEN g.transactions END,
          'total_amount', CASE WHEN g.subjects >= 5 THEN (g.cents / 100)::numeric(22,2)::text END
        ) ORDER BY d.department_id COLLATE "C", c.ordinal), '[]'::jsonb)
    INTO missing_rate, output_rows
    FROM departments AS d CROSS JOIN categories AS c
    LEFT JOIN grouped AS g ON g.department_id = d.department_id AND g.category = c.category;

    IF missing_rate THEN
        RAISE EXCEPTION 'A dated exchange rate is unavailable';
    END IF;
    INSERT INTO tc_analytics.reports AS report (owner_id, organization_id, captured_department_ids, rows)
    VALUES (tc_analytics.report_actor(), p_org, captured, output_rows) RETURNING report.report_id INTO report_id;
    RETURN report_id;
END
$$;
REVOKE ALL ON FUNCTION tc_analytics.create_report(text, timestamptz, timestamptz, text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION tc_analytics.create_report(text, timestamptz, timestamptz, text) TO authenticated;
