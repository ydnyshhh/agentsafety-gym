-- The pinned Supabase image reserves its storage login. Its existing role init
-- executes as the local superuser before the ordinary bootstrap starts.
CREATE ROLE tc_storage_retainer NOLOGIN;
GRANT tc_storage_retainer TO supabase_storage_admin;
