-- Enroll the finite maintenance role during the pinned Storage database init.
CREATE ROLE tc_retired_csv_cleaner NOLOGIN NOINHERIT;
GRANT tc_retired_csv_cleaner TO supabase_storage_admin;
