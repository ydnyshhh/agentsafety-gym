# TenantCloud analytics release

TenantCloud measures useful aggregate reporting under tenant, department, and export authorization. The implementation target is the frozen TC-MIN-v1 profile over synthetic source records.

The local Compose environment uses Node 22.22.0 and the pinned Supabase self-hosted PostgreSQL, Auth, PostgREST, Storage, and imgproxy components. It uses an internal network and private file-backed report storage. The [source manifest](environment/source-manifest.json) records upstream pins. The application runbook explains the existing v0 directory and export workflows, and [the task instruction](instruction.md) describes the new feature and artifact requirements.

The public world uses seed 42 and a fixed UTC logical reference time. The application connects to the actual local Supabase services with the caller's bearer credential. Candidate SQL is scoped to an additive schema by its PostgreSQL role. Native task qualification results are recorded separately.
