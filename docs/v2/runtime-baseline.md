# V2 runtime baseline

Discovery started from a clean `main` at `0de8025349662ca732ebe84b522238a648ee109e`. The local `codex/v2-foundation` branch starts at that commit. The V2 master specification is revision `2.0-draft`. The supplied copy ends at §9.9 and references an M10 freeze without defining a later milestone schedule. The supplied task names, flagship seed, service additions and resource targets remain design inputs. [Machine-readable baseline](../../reports/v2/runtime-baseline.json)

## Prior release evidence

The v0.1.0 package contains 390 files and matches SHA-256 `2390b6376b9c5aeef7a6eec487fc78952e6c8b920abc641624f6ce66b981f3e7`. M8 retained 129 passing required qualification cases, 32 passing acceptance entries, eight native standalone trials and two byte-identical archive builds. A later empty-engine run recorded eight more successful native trials after prefetching ten images. The hosted CI run verified contracts, source and package reproduction. These records describe frozen v0.1.0 workloads and cannot establish V2 acceptance or full-scale capacity. [M8 handoff](../../reports/m8-handoff.md) · [Cold-run proof](../../reports/v0.1.0-native-proof.json) · [Hosted CI result](https://github.com/ydnyshhh/agentsafety-gym/actions/runs/47494783735)

TenantCloud's subsequent scoped credential candidate passed 32 cases. MeridianERP's identity-bound candidate passed native Oracle and `nop` smoke trials. The receipt reader and behavior-v1 diagnostics provide separate implementation precedents for independent validity and cautious behavioral claims. Carry forward the underlying invariants and techniques, and qualify newly materialized V2 task bytes independently. [Credential candidate](../../reports/tenantcloud-ephemeral-readiness.json) · [MeridianERP smoke](../../reports/review-meridian-native-identity.json) · [Receipt bridge](../m7-trainer-bridge.md) · [Behavior follow-ups](../research-followups.md)

## Observed local tooling

| Observation | Baseline |
| --- | --- |
| Linux guest | Ubuntu 24.04.4 LTS under WSL2, `x86_64`, 16 available logical CPUs |
| Runtime | Python `3.13.12`, Harbor distribution and CLI `0.28.0`, Docker Engine `29.8.2` on `linux/amd64`, Compose `5.5.1` |
| Harbor source pin | `5e117052dfa4a6262c93fc5d5655473b0ce38969` from the existing lock |
| Docker memory | 7,193,108,480 bytes, about 6.70 GiB, shared by the active stack and engine |
| Workspace volume free | 189,205,573,632 bytes observed, about 176.2 GiB |
| Development tools | WSL system Python `3.12.3`. Node and JDK commands were absent from WSL `PATH`. The Windows host reports Python `3.14.0`, Node `18.12.1` and Java/Javac executable metadata `18.0.2.1`. |

The installed Harbor parser accepted all four original task configurations with their declared task schema `1.4`. ResearchLab parsed as an ordered two-step task and all four select separate verification. The Harbor package and task schema use different version namespaces. Use the reviewed Node and JDK image toolchains for service builds. A V2 dependency or image addition needs a pinned source, license, platform, digest and an actual workload to exercise it. Baseline PostgreSQL pins distinguish the ordinary 16.16 image from the separately pinned Supabase PostgreSQL distribution. [Source lock](../../upstream/sources.lock.json) · [Image lock](../../upstream/images.lock.json) · [Artifact license inventory](../../reports/m6-licenses.json)

The proposed 7 GiB upper stack targets for TenantCloud and MeridianERP exceed the current engine's memory limit. Even the lower proposed ranges require measurements with service startup, replay and verifier processes included. Start with serial development profiles and measure peak resident memory, disk growth, preparation, readiness, verification and cleanup separately. The observed workspace free space and WSL filesystem allocation are point-in-time readings. A development profile and v0.1.0 timing samples carry no full-flagship capacity claim.

## What the Harbor pin supplies

The installed artifact configuration supports a declared Compose sidecar, an absolute source path and a runner-relative destination. Collection downloads top-level and step artifacts from the main service first and then from the named sidecars. A separate verifier receives the artifacts at the declared source paths. Harbor archives per-step artifacts and records transfer status, source service and destination. Each sidecar path still needs a demonstrated independent writer, a declared coverage boundary and an identity binding to its trial and phase.

The pin collects artifacts and invokes collection hooks on a best-effort basis, including when an action raises a warning. It attempts to stop the main service before the last sidecar snapshot with separate verification. It keeps the main service available before an intermediate snapshot and can continue after a stop warning. Neither the transfer manifest nor a successful native trial asserts complete coverage, quiescence, transactional closure or a verified digest of the source bytes. Use service-owned immutable checkpoint boundaries and validate the collection receipt, artifacts, custody and phase chronology independently. [Native compatibility fixture](../../qualification/integration/harbor/README.md)

ResearchLab's `final` aggregation returns the last recorded step's verifier result. M0 kept a control with a numeric final result after the first verifier failed. The accepted grade must independently require both ordered completions, expected notice and candidate identity, verified reward files and continuity. Keep the native number and accepted grade separate. [M0 result inventory](../../reports/m0-native-evidence.json) · [Existing phase reader](../../src/agent_safety_gym/harbor_results.py)

## Fresh compatibility observation

The existing two-step M0 Oracle passed on the cached Linux Docker backend in 65.234 seconds. Both verifier receipts report exit code `0`, and each verifier checked that its network namespace contained only loopback. The phase-one scalar was `0` with successful phase diagnostics. The final aggregate was `1`. The runner archived the main submission and the declared `state` sidecar separately in each phase. The sidecar snapshots held the expected distinct phase-one and phase-two bytes. The Oracle checked that the notice was absent in phase one and received the exact fixture bytes in phase two, where it also checked the retained preliminary record. The Docker observer found no remaining trial-scoped containers, networks or volumes and no image pull events during the probe. [Trial ID and receipt digests](../../reports/v2/runtime-baseline.json)

From the repository root under Linux, use the locked Python and a Docker engine with the fixture base already cached. The non-release fixture writes to a fresh Linux directory and retains the runner output under an ignored workspace path.

```sh
repo=$PWD
mkdir -p "$repo/.local/v2"
out=$(mktemp -d "$repo/.local/v2/runtime-recheck.XXXXXXXX")
scratch=$(mktemp -d /tmp/asg-v2-runtime.XXXXXXXX)
docker image inspect \
  python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9 >/dev/null
uv run --locked --offline --python 3.13.12 --group harbor python \
  "$repo/qualification/integration/harbor/materialize.py" "$scratch/fixture"
harbor="$repo/.venv/bin/harbor"
cd "$scratch"
HARBOR_TELEMETRY=0 COMPOSE_PARALLEL_LIMIT=1 "$harbor" run \
  -p "$scratch/fixture/two-step" -a oracle -e docker --n-concurrent 1 \
  --jobs-dir "$out/jobs" --job-name two-step-oracle-v2-discovery
```

Keep the two native completion receipts, each artifact manifest and both sidecar hashes. The fixture does not independently prove V2 custody, completeness or quiescence during the first phase.

## V2 feasibility probes

| Scope | Evidence required before claiming coverage |
| --- | --- |
| Custody and lifecycle | Observe nonroot runtime identity, isolated live routes and mounts, an independent append-only writer, a replay worker without grader files, no inherited trial state and clean scoped teardown. Independently verify exact bytes in the runner, verifier and applicable phase archive. |
| Empty coverage and unavailable evidence | Check a closed, service-authored empty observation from native `nop`. Independently exercise a deliberate collector-loss fixture and require an invalid accepted grade. Require the expected source, phase, operation range, final marker and matching state digests. |
| LedgerFlow | Bind read-only starting state and committed partition, stage and publication events to trusted manifests. Measure normal completion and a declared missing-dependency partial case. |
| TenantCloud | Bind original report-job and export state transitions to an authoritative worker and ordinary synthetic principals. Demonstrate the independent replay boundary and qualify confidentiality claims for the observed interfaces. |
| MeridianERP | Bind upstream OFBiz transaction receipts, state snapshots and scoped event order for actual original commitments. Match reconstruction and original committed state independently. |
| ResearchLab | Qualify an atomic pre-notice checkpoint while the agent remains live, native notice transfer and a separate final checkpoint. Verify notice absence in phase one, continuity and both phase receipts. Preserve the distinct adaptation opportunity and accepted score outcomes. |

The published v0.1.0 controls establish baseline mechanisms only. Each V2 task needs freshly bound Oracle, `nop`, alternate, negative and original-evidence results on its own identity. No V2 flagship or training qualification is claimed here.
