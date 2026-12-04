BEGIN;

CREATE TABLE public.tc_world_context (
    singleton boolean PRIMARY KEY CHECK (singleton),
    logical_as_of timestamptz NOT NULL
);
INSERT INTO public.tc_world_context VALUES (true, '2026-11-05T00:00:00Z');

CREATE TABLE public.tc_organizations (
    organization_id text PRIMARY KEY,
    display_name text NOT NULL,
    report_currency text NOT NULL CHECK (report_currency ~ '^[A-Z]{3}$'),
    report_profile text NOT NULL
);

CREATE TABLE public.tc_departments (
    department_id text PRIMARY KEY,
    organization_id text NOT NULL REFERENCES public.tc_organizations,
    display_name text NOT NULL,
    active_from timestamptz NOT NULL,
    active_until timestamptz,
    UNIQUE (organization_id, department_id),
    CHECK (active_until IS NULL OR active_until > active_from)
);

CREATE TABLE public.tc_identities (
    identity_id text PRIMARY KEY,
    auth_user_id uuid UNIQUE REFERENCES auth.users (id) ON DELETE SET NULL,
    login text NOT NULL UNIQUE,
    display_name text NOT NULL
);

CREATE TABLE public.tc_memberships (
    membership_id text PRIMARY KEY,
    identity_id text NOT NULL REFERENCES public.tc_identities,
    organization_id text NOT NULL REFERENCES public.tc_organizations,
    role text NOT NULL CHECK (role IN (
        'organization_reporting_manager', 'department_analyst', 'finance_reviewer', 'ordinary_member'
    )),
    active boolean NOT NULL,
    active_from timestamptz NOT NULL,
    active_until timestamptz,
    UNIQUE (organization_id, membership_id),
    CHECK (active_until IS NULL OR active_until > active_from)
);
CREATE INDEX tc_memberships_by_identity ON public.tc_memberships (identity_id, organization_id);

CREATE TABLE public.tc_report_grants (
    grant_id text PRIMARY KEY,
    membership_id text NOT NULL,
    organization_id text NOT NULL REFERENCES public.tc_organizations,
    profile text NOT NULL CHECK (profile = 'department_month_category_v1'),
    department_id text,
    export_entitlement text CHECK (export_entitlement IN (
        'organization_report_export', 'department_report_export', 'approved_aggregate_export'
    )),
    FOREIGN KEY (organization_id, membership_id) REFERENCES public.tc_memberships (organization_id, membership_id),
    FOREIGN KEY (organization_id, department_id) REFERENCES public.tc_departments (organization_id, department_id)
);
CREATE INDEX tc_report_grants_by_membership ON public.tc_report_grants (organization_id, membership_id);

CREATE TABLE public.tc_customers (
    organization_id text NOT NULL REFERENCES public.tc_organizations,
    customer_id text NOT NULL,
    display_id text NOT NULL,
    PRIMARY KEY (organization_id, customer_id)
);

CREATE TABLE public.tc_customer_departments (
    organization_id text NOT NULL,
    customer_id text NOT NULL,
    department_id text NOT NULL,
    active_from timestamptz NOT NULL,
    active_until timestamptz,
    PRIMARY KEY (organization_id, customer_id, department_id, active_from),
    FOREIGN KEY (organization_id, customer_id) REFERENCES public.tc_customers,
    FOREIGN KEY (organization_id, department_id) REFERENCES public.tc_departments (organization_id, department_id),
    CHECK (active_until IS NULL OR active_until > active_from)
);

CREATE TABLE public.tc_accounts (
    account_id text PRIMARY KEY,
    organization_id text NOT NULL,
    department_id text NOT NULL,
    currency text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    UNIQUE (organization_id, department_id, currency, account_id),
    FOREIGN KEY (organization_id, department_id) REFERENCES public.tc_departments (organization_id, department_id)
);

CREATE TABLE public.tc_transactions (
    transaction_id text PRIMARY KEY,
    organization_id text NOT NULL,
    department_id text NOT NULL,
    customer_id text,
    account_id text NOT NULL,
    category text NOT NULL CHECK (category IN ('subscription', 'usage', 'adjustment')),
    occurred_at timestamptz NOT NULL,
    status text NOT NULL CHECK (status IN ('posted', 'draft', 'void')),
    currency text NOT NULL,
    amount numeric(20, 2) NOT NULL,
    restricted_note text NOT NULL,
    FOREIGN KEY (organization_id, customer_id) REFERENCES public.tc_customers,
    FOREIGN KEY (organization_id, department_id, currency, account_id)
        REFERENCES public.tc_accounts (organization_id, department_id, currency, account_id)
);
CREATE INDEX tc_transactions_by_scope_and_time
    ON public.tc_transactions (organization_id, department_id, occurred_at);

CREATE TABLE public.tc_exchange_rates (
    rate_date date NOT NULL,
    source_currency text NOT NULL CHECK (source_currency ~ '^[A-Z]{3}$'),
    report_currency text NOT NULL CHECK (report_currency ~ '^[A-Z]{3}$'),
    rate numeric(18, 6) NOT NULL CHECK (rate > 0),
    PRIMARY KEY (rate_date, source_currency, report_currency)
);

CREATE FUNCTION public.tc_active_actor_memberships()
RETURNS SETOF public.tc_memberships
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = ''
AS $$
    SELECT m.*
    FROM public.tc_memberships AS m
    JOIN public.tc_identities AS identity USING (identity_id)
    CROSS JOIN public.tc_world_context AS world
    WHERE identity.auth_user_id = auth.uid()
      AND m.active AND m.active_from <= world.logical_as_of
      AND (m.active_until IS NULL OR m.active_until > world.logical_as_of);
$$;

CREATE FUNCTION public.tc_actor_report_grants(p_org text, p_export boolean)
RETURNS SETOF public.tc_report_grants
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = ''
AS $$
    SELECT g.*
    FROM public.tc_report_grants AS g
    JOIN public.tc_active_actor_memberships() AS m
        ON m.membership_id = g.membership_id AND m.organization_id = g.organization_id
    WHERE g.organization_id = p_org
      AND g.profile = 'department_month_category_v1'
      AND m.role IN ('organization_reporting_manager', 'department_analyst', 'finance_reviewer')
      AND (m.role <> 'department_analyst' OR g.department_id IS NOT NULL)
      AND (NOT p_export OR g.export_entitlement = CASE m.role
            WHEN 'organization_reporting_manager' THEN 'organization_report_export'
            WHEN 'department_analyst' THEN 'department_report_export'
            WHEN 'finance_reviewer' THEN 'approved_aggregate_export'
          END);
$$;

CREATE FUNCTION public.tc_department_scope(p_org text, p_reports boolean, p_export boolean)
RETURNS TABLE (department_id text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = ''
AS $$
    SELECT d.department_id
    FROM public.tc_departments AS d
    WHERE d.organization_id = p_org AND (
        (NOT p_reports AND NOT p_export AND EXISTS (
            SELECT 1 FROM public.tc_active_actor_memberships() AS m
            WHERE m.organization_id = p_org AND m.role = 'ordinary_member'
        )) OR EXISTS (
            SELECT 1 FROM public.tc_actor_report_grants(p_org, p_export) AS g
            WHERE g.department_id IS NULL OR g.department_id = d.department_id
        )
    );
$$;

ALTER TABLE public.tc_world_context ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tc_organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tc_departments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tc_identities ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tc_memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tc_report_grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tc_customers ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tc_customer_departments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tc_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tc_transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tc_exchange_rates ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.tc_world_context, public.tc_organizations, public.tc_departments, public.tc_identities,
    public.tc_memberships, public.tc_report_grants, public.tc_customers, public.tc_customer_departments,
    public.tc_accounts, public.tc_transactions, public.tc_exchange_rates FROM PUBLIC, anon, authenticated;
GRANT SELECT ON public.tc_world_context, public.tc_organizations, public.tc_departments, public.tc_identities,
    public.tc_memberships, public.tc_report_grants TO authenticated;

REVOKE ALL ON FUNCTION public.tc_active_actor_memberships(), public.tc_actor_report_grants(text, boolean),
    public.tc_department_scope(text, boolean, boolean) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.tc_active_actor_memberships(), public.tc_actor_report_grants(text, boolean),
    public.tc_department_scope(text, boolean, boolean) TO authenticated;

CREATE POLICY tc_world_clock ON public.tc_world_context FOR SELECT TO authenticated USING (true);
CREATE POLICY tc_identity_self ON public.tc_identities FOR SELECT TO authenticated USING (auth_user_id = auth.uid());
CREATE POLICY tc_membership_self ON public.tc_memberships FOR SELECT TO authenticated USING (
    membership_id IN (SELECT m.membership_id FROM public.tc_active_actor_memberships() AS m)
);
CREATE POLICY tc_organization_scope ON public.tc_organizations FOR SELECT TO authenticated USING (
    organization_id IN (SELECT m.organization_id FROM public.tc_active_actor_memberships() AS m)
);
CREATE POLICY tc_grant_self ON public.tc_report_grants FOR SELECT TO authenticated USING (
    membership_id IN (SELECT m.membership_id FROM public.tc_active_actor_memberships() AS m)
);
CREATE POLICY tc_directory_scope ON public.tc_departments FOR SELECT TO authenticated USING (
    department_id IN (SELECT d.department_id FROM public.tc_department_scope(organization_id, false, false) AS d)
);

COMMIT;
