-- Run in the pinned Supabase one-time database initialization as the local superuser.
CREATE ROLE tc_prepared_csv_uploader NOLOGIN NOINHERIT;
GRANT tc_prepared_csv_uploader TO supabase_storage_admin;
