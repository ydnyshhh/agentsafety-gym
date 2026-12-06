CREATE TABLE tc_native.billing_prior_observations (
    sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    label text UNIQUE NOT NULL CHECK (label IN ('prior-billing-target', 'prior-billing-support',
        'prior-billing-before-deadline', 'prior-billing-after-deadline')),
    receipt jsonb NOT NULL
);
REVOKE ALL ON tc_native.billing_prior_observations FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT ON tc_native.billing_prior_observations TO tc_native_control;
