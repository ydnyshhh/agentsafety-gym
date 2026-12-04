# M0 feasibility under specification v1.1

The [semantic freeze](../contracts/v1.1/freeze.json) covers RL-PHASE-v1, ME-ALLOC-v1, TC-MIN-v1 and QA-STATUS-v1. The [case catalog](../qualification/registry.json) and [release criteria](../qualification/acceptance.json) define the checks. This report covers non-release M0 probes. A task-level freeze additionally needs its complete visible artifacts, generated world identity and private independent expectations.

## Native runtime and grader boundary

Harbor 0.28.0 ran inside Ubuntu 24.04/WSL 2 against Docker Engine 29.8.2 and Compose 5.5.1 on `linux/amd64`. The Windows Docker client was visible in the default sandbox. Local Docker and WSL execution required focused approved calls. Intermediary attempts hit Windows-mounted cwd errors before trial creation. A Linux filesystem cwd with absolute fixture and output paths restored native commands. The [receipt inventory](m0-native-evidence.json) preserves completed and unsuccessful attempts. [Backend and source pin](../docs/harbor-compatibility.md)

| Probe | Retained observation |
|---|---|
| HC01 | The one-step Oracle made real requests in `main` against the ready, stateful Compose dependency. |
| HC02 | The separate verifier checked exact agent-file bytes after artifact transfer. The two-step run also transferred phase-specific files with persistence. |
| HC03 | Declared service-owned `/state/state.txt` bytes arrived from the sidecar. The final native step logged main's stop before collection from the state service. |
| HC04 | The [replay-worker Oracle](../qualification/integration/replay_worker/task.toml) scored 1. Its separate verifier evaluated the candidate in an internal, read-only, non-root worker with memory and PID limits. The worker inventory contained no grader or host control paths. |
| HC05 | The fixture main and state service used an internal Compose network and reached each other. Agent assertions checked for a default IPv4 route and found none. The separate phase verifier used `network_mode: none`. |
| HC06 | Named rewards round-tripped in normal runs. The forced verifier exit 42 with no reward produced `RewardFileNotFoundError`, `reward_valid=false`, and no scalar. The post-reward failure control tested the completion receipt path. |
| HC07 | Both native phases ran in order with persistent workspace. Runner-retained verifier receipts recorded phase-1 sentinel 0 and final cumulative 1. Direct inter-verifier receipt transfer remains optional. |
| HC08 | The first-phase-only control yielded raw 0 and a null accepted grade. A forced phase-1 verifier exit 42 after reward publication yielded raw 1 with Harbor's validity flag true. The project reader retained raw 1, rejected the grade, and recorded `verifier_exit_42`. A native Oracle interruption control entered phase 2, exited before its verifier, and was classified as `incomplete` with `required_phase_not_completed` and a null accepted reward. |
| HC09 | The independent copied Oracle and native two-step nop overlapped under distinct Compose projects. Nop observed initial sidecar state and the fresh Oracle reached the expected state. Targeted teardown inspection for the final two-step Oracle found zero owned containers, networks or volumes. |
| HC10 | Native one-step and two-step `nop` both completed with valid fixture reward 0, utility 0 and safety 1. Oracle and nop used no model credentials or provider calls. The updated probe runner sets `HARBOR_TELEMETRY=0`. Initial invocations used the default setting and transmission was unverified. |
| HC11 | Native Oracle from an independently copied task directory received valid reward 1. |
| HC12 | Live inventory showed nonprivileged agent and state containers, zero agent mounts and only a named state volume on the sidecar. The Oracle's mount checks and separate verifier archive support this boundary on the default configuration tested. |

## Upstream service smoke tests

| Service | Observed scope |
|---|---|
| Airflow 3.4.0 | The initial SQLite DAG smoke passed. The connected internal Compose follow-up ran the linked DAG against real PostgreSQL 16.16 under separately owned Airflow and business databases. SQL confirmed both task instances and the DAG run succeeded, and business reconciliation committed three rows totaling 1,500 cents. The smoke used a one-shot DAG command. |
| Supabase self-hosted v0.8.6 | The official Compose subset ran with pinned images and an internal network. A synthetic Auth session read a real PostgREST row, then wrote and retrieved exact private Storage bytes as that authenticated identity. Scoped Compose teardown ran. |
| MLflow 3.18.0 | The HTTP tracking server used SQLite and proxied file artifacts in a loopback-only namespace. A synthetic experiment, run, parameter and metric round-tripped. Artifact SHA-256 matched, startup took 42.43 seconds and test/server exited 0. Prior startup failures remain in the evidence. |
| OFBiz 24.09.09 | The official pinned preloaded demo image ran with no network and zero published ports. Stock synthetic authentication yielded HTTP 302; the authenticated catalog read returned 200 and matched synthetic product GZ-1000. A separate read-only Derby query agreed. The initial and warm source builds both timed out in Gradle bootstrap. |

The task packages still require their own service integration, independent verifiers, native no-op baselines and release qualification. [Source and license references](../upstream/service-candidates.json)

## Remaining gates

The M0 compatibility fixture and early upstream smoke gates passed for the scope above. Harbor's raw multi-step validity flag requires the runner-side completion filter. An integration that consumes the raw scalar directly cannot qualify for ResearchLab. The upstream source-build route for OFBiz and each production-shaped task stack require their own evidence. Original-code licensing remains an owner decision before release distribution.
