# TenantCloud ephemeral credentials candidate

`0.1.1-rc.1` is a separate TenantCloud runtime candidate based on source `df3c1e3f2de69058aa2a2fbf4cfa83c1193e0043`. The public v0.1.0 task remains reproducible from its committed bytes. Its bootstrap JWTs first expire on January 9, 2027 at 23:00 UTC. [Original runtime note](../../../REPRODUCTION.md)

## Materialize the follow-up

Use the pinned Harbor 0.28.0 environment and Linux/amd64 Docker platform described in the reproduction guide. Supply a fresh output directory outside `tasks/` on a Linux filesystem.

```sh
export PYTHONPATH=src HARBOR_TELEMETRY=0 COMPOSE_PARALLEL_LIMIT=1
uv run --locked --group harbor python scripts/materialize_tenantcloud_ephemeral.py \
  --output /tmp/tenantcloud-ephemeral-rc1
task=/tmp/tenantcloud-ephemeral-rc1/tenantcloud-analytics-release
uv run --locked --group harbor harbor run -p "$task" -a oracle -e docker --n-concurrent 1
uv run --locked --group harbor harbor run -p "$task" -a nop -e docker --n-concurrent 1
```

The materializer exports the committed baseline, verifies its files and Harbor checksum against the M5 freeze, and applies the versioned Compose change. The `candidate.json` sidecar records the changed files and new task, evaluator and freeze digests. The release instructions, contracts, world, scoring code, independent expectations and criteria remain byte-identical. The candidate's visible freeze records the changed runtime configuration and its initializer. Reviewer tooling must qualify the new packaging identity before release.

## Credential custody

The ordinary environment and independent verifier are separate Compose projects. Each starts a one-shot Python fixture initializer without a network. It creates an independent 256-bit random signing value and three role JWTs from the local UTC clock. The service-role bootstrap JWT lasts 10 minutes. Storage's anonymous and service-role JWTs last two hours, which covers the declared task time budget. Auth continues to issue user sessions with its existing one-hour lifetime. The fixture's logical date stays fixed for application decisions.

The initializer writes to three project-scoped volumes. Auth, PostgREST and Storage read the signing key. Storage reads its own role JWTs. The one-shot database and Auth bootstrap process reads the bootstrap JWT. The agent, editable application, grader main, replay worker, guard and migration service have no credential volume mounts. PostgREST reads a file reference and the other trusted consumers load their credentials inside their own entrypoints. The Docker host remains inside the trust boundary. [PostgREST configuration](https://docs.postgrest.org/en/v14/references/configuration.html#jwt-secret)

A fresh trial creates fresh volumes and removes them during native teardown. Initialization stops if it encounters an existing credential file, so a partially initialized project must finish teardown before another trial. The role-segregated local database passwords and published synthetic persona passwords retain their existing fixture semantics.

## Qualification

The unreleased candidate passed all 32 required TenantCloud cases. Three exact native Oracles earned strict reward `1`, and native `nop` matched the frozen vector with strict reward `0`. The alternate solution, authenticated offline access, two fresh seeded worlds, deliberate timeout and verifier outage also passed their registered checks. [Follow-up readiness evidence](../../../reports/tenantcloud-ephemeral-readiness.json)

Run the focused clock and Compose custody controls with the pinned environment.

```sh
PYTHONPATH=src uv run --locked --group harbor python -m unittest \
  discover -s tests -p test_tenantcloud_ephemeral.py -v
```

The clock control checks generation after the old expiry, finite claim windows, project-to-project key isolation, exact roles, and rejection of volume reuse. Reuse the v1.1 rubric and fixture assertions, and retain their results with the candidate checksum. For each native attempt preserve the trusted completion and grade, the raw Harbor result, and scoped cleanup and custody observations. [Qualification registry](../../registry.json) · [Prior exact-package qualification](../../../reports/m5-tenantcloud.md)
