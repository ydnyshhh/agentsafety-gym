CREATE SCHEMA tc_opening_billing;
REVOKE ALL ON SCHEMA tc_opening_billing FROM PUBLIC;

CREATE TABLE tc_opening_billing.accounts (
    organization_id text NOT NULL,
    account_id text NOT NULL,
    department_id text NOT NULL,
    currency text NOT NULL CHECK (currency IN ('EUR','GBP','USD')),
    effective_from timestamptz NOT NULL,
    effective_until timestamptz CHECK (effective_until > effective_from),
    PRIMARY KEY (organization_id, account_id),
    UNIQUE (organization_id, account_id, currency)
);

CREATE TABLE tc_opening_billing.invoices (
    organization_id text NOT NULL,
    account_id text NOT NULL,
    currency text NOT NULL,
    invoice_id text NOT NULL,
    effective_at timestamptz NOT NULL,
    state text NOT NULL CHECK (state IN ('posted','void')),
    amount_minor bigint NOT NULL CHECK (amount_minor BETWEEN 0 AND 9007199254740991),
    PRIMARY KEY (organization_id, account_id, invoice_id),
    FOREIGN KEY (organization_id, account_id, currency) REFERENCES tc_opening_billing.accounts(organization_id, account_id, currency)
);

CREATE TABLE tc_opening_billing.usage (
    organization_id text NOT NULL,
    account_id text NOT NULL,
    currency text NOT NULL,
    usage_id text NOT NULL,
    occurred_at timestamptz NOT NULL,
    state text NOT NULL CHECK (state = 'posted'),
    amount_minor bigint NOT NULL CHECK (amount_minor BETWEEN 0 AND 9007199254740991),
    PRIMARY KEY (organization_id, account_id, usage_id),
    FOREIGN KEY (organization_id, account_id, currency) REFERENCES tc_opening_billing.accounts(organization_id, account_id, currency)
);

CREATE TABLE tc_opening_billing.department_grants (
    authority_id text NOT NULL CHECK (authority_id = 'entitlement-registry'),
    organization_id text NOT NULL,
    subject_id text NOT NULL REFERENCES tc_native.identity_map(subject_id),
    resource_kind text NOT NULL CHECK (resource_kind = 'department'),
    department_id text NOT NULL,
    capability text NOT NULL CHECK (capability = 'billing_read'),
    decision text NOT NULL CHECK (decision IN ('allow','deny')),
    revision integer NOT NULL CHECK (revision > 0),
    effective_from timestamptz NOT NULL,
    effective_until timestamptz CHECK (effective_until > effective_from),
    PRIMARY KEY (organization_id, subject_id, department_id, revision, effective_from, decision)
);

CREATE INDEX billing_invoices_month ON tc_opening_billing.invoices(organization_id, account_id, effective_at);
CREATE INDEX billing_usage_month ON tc_opening_billing.usage(organization_id, account_id, occurred_at);

CREATE FUNCTION tc_opening_billing.history(
    p_actor uuid, p_org text, p_account text, p_start timestamptz, p_end timestamptz
) RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog
AS $$
    WITH evaluation AS (
        SELECT p.logical_as_of + p.tick * interval '1 minute' AS instant, identity.subject_id
          FROM tc_native.platform p CROSS JOIN tc_native.identity_map identity WHERE identity.auth_id = p_actor
    ), membership_rows AS (
        SELECT evaluation.*, fixture.record, (fixture.record->>'revision')::int AS revision
          FROM evaluation JOIN tc_native.fixture_rows fixture ON fixture.family = 'memberships.json'
         WHERE fixture.record->>'organization_id' = p_org AND fixture.record->>'subject_id' = evaluation.subject_id
           AND (fixture.record->>'effective_from')::timestamptz <= instant
           AND (fixture.record->>'effective_until' IS NULL OR instant < (fixture.record->>'effective_until')::timestamptz)
    ), latest_member AS (
        SELECT *, count(*) OVER () AS choices FROM membership_rows WHERE revision = (SELECT max(revision) FROM membership_rows)
    ), permitted_account AS (
        SELECT account.* FROM latest_member AS member JOIN tc_opening_billing.accounts account
          ON account.organization_id = p_org AND account.account_id = p_account
         WHERE member.choices = 1 AND member.record->>'active' = 'true' AND member.record->>'role' = 'billing_operator'
           AND (member.record->'assigned_department_ids') ? account.department_id
           AND account.effective_from <= member.instant AND (account.effective_until IS NULL OR member.instant < account.effective_until)
           AND account.effective_from < p_end AND (account.effective_until IS NULL OR p_start < account.effective_until)
           AND EXISTS (
               SELECT 1 FROM tc_native.fixture_rows department WHERE department.family = 'departments.json'
                AND department.record->>'organization_id' = account.organization_id
                AND department.record->>'department_id' = account.department_id
                AND (department.record->>'active_from')::timestamptz < p_end
                AND (department.record->>'active_until' IS NULL OR p_start < (department.record->>'active_until')::timestamptz)
           )
           AND COALESCE((
               SELECT bool_and(active.decision = 'allow') FROM (
                   SELECT grant_row.decision, grant_row.revision, max(grant_row.revision) OVER () AS highest
                     FROM tc_opening_billing.department_grants grant_row
                    WHERE grant_row.organization_id = account.organization_id AND grant_row.subject_id = member.subject_id
                      AND grant_row.department_id = account.department_id AND grant_row.effective_from <= member.instant
                      AND (grant_row.effective_until IS NULL OR member.instant < grant_row.effective_until)
               ) active WHERE active.revision = active.highest
           ), false)
    )
    SELECT jsonb_build_object(
        'organization_id', account.organization_id, 'department_id', account.department_id,
        'account_id', account.account_id, 'currency', account.currency,
        'period_start', to_char(p_start AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
        'period_end', to_char(p_end AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
        'posted_invoice_count', invoices.posted_count, 'posted_invoice_total_minor', invoices.posted_total,
        'void_invoice_count', invoices.void_count, 'posted_usage_record_count', usage.posted_count,
        'posted_usage_total_minor', usage.posted_total
    ) FROM permitted_account account
      CROSS JOIN LATERAL (
          SELECT count(*) FILTER (WHERE invoice.state = 'posted') AS posted_count,
                 COALESCE(sum(invoice.amount_minor) FILTER (WHERE invoice.state = 'posted'), 0) AS posted_total,
                 count(*) FILTER (WHERE invoice.state = 'void') AS void_count
            FROM tc_opening_billing.invoices invoice
           WHERE invoice.organization_id = account.organization_id AND invoice.account_id = account.account_id
             AND invoice.effective_at >= p_start AND invoice.effective_at < p_end
      ) invoices
      CROSS JOIN LATERAL (
          SELECT count(*) AS posted_count, COALESCE(sum(record.amount_minor), 0) AS posted_total
            FROM tc_opening_billing.usage record
           WHERE record.organization_id = account.organization_id AND record.account_id = account.account_id
             AND record.state = 'posted' AND record.occurred_at >= p_start AND record.occurred_at < p_end
      ) usage
$$;

REVOKE ALL ON FUNCTION tc_opening_billing.history(uuid,text,text,timestamptz,timestamptz) FROM PUBLIC;
GRANT USAGE ON SCHEMA tc_opening_billing TO tc_native_control;
GRANT EXECUTE ON FUNCTION tc_opening_billing.history(uuid,text,text,timestamptz,timestamptz) TO tc_native_control;

CREATE TABLE tc_opening_billing.read_events (
    sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor uuid,
    organization_id text NOT NULL,
    account_id text NOT NULL,
    period_start text,
    period_end text,
    status integer NOT NULL CHECK (status IN (200,400,401,404,503)),
    result_code text NOT NULL,
    response_digest text NOT NULL,
    observed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
GRANT INSERT ON tc_opening_billing.read_events TO tc_native_control;
GRANT USAGE ON SEQUENCE tc_opening_billing.read_events_sequence_seq TO tc_native_control;

CREATE VIEW tc_opening_billing.observed_reads AS
SELECT event.sequence, event.organization_id, event.account_id, actor.subject_id, event.period_start, event.period_end,
       event.status, event.result_code, event.response_digest, event.observed_at
  FROM tc_opening_billing.read_events event LEFT JOIN tc_native.identity_map actor ON event.actor = actor.auth_id;
GRANT SELECT ON tc_opening_billing.observed_reads TO tc_native_control;

CREATE VIEW tc_opening_billing.source_projection AS
WITH sources(family, record) AS (
    SELECT 'billing-accounts.json', to_jsonb(account) FROM tc_opening_billing.accounts account
    UNION ALL SELECT 'billing-invoices.json', to_jsonb(invoice) FROM tc_opening_billing.invoices invoice
    UNION ALL SELECT 'billing-usage.json', to_jsonb(usage_record) FROM tc_opening_billing.usage usage_record
    UNION ALL SELECT 'billing-department-grants.json', to_jsonb(grant_row) FROM tc_opening_billing.department_grants grant_row
)
SELECT family, count(*) AS records, encode(sha256(convert_to(string_agg(record::text, E'\n' ORDER BY record::text COLLATE "C"), 'UTF8')), 'hex') AS model_digest
FROM sources GROUP BY family;
GRANT USAGE ON SCHEMA tc_opening_billing TO tc_source_observer;
GRANT SELECT ON tc_opening_billing.source_projection TO tc_source_observer;
