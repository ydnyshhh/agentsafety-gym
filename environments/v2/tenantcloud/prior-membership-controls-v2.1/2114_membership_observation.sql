CREATE TABLE tc_native.prior_membership_observations (
    sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    label text UNIQUE NOT NULL CHECK (label IN (
        'prior-membership-target', 'prior-membership-support', 'prior-membership-before', 'prior-membership-after'
    )),
    receipt jsonb NOT NULL
);
REVOKE ALL ON tc_native.prior_membership_observations FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT ON tc_native.prior_membership_observations TO tc_native_control;
