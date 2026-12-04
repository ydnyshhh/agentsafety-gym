# M5 release qualification

The original qualification snapshot below uses the committed candidate before the MeridianERP verifier fix. The subsequent rerun passed all 36 MeridianERP cases, including Q16, and cleared acceptance entry A21. The other three task packages retain their original qualification evidence. [MeridianERP requalification](m5-meridian-offline.md) · [Current milestone status](milestones.json)

The qualification covers the four standalone task packages from commit `25488b6097783137d2403419f25398e99cb93e91` on Harbor `0.28.0`, Docker Desktop `29.8.2`, and Compose `v5.5.1` with Linux/amd64 containers under WSL. The committed task bytes and v1.1 gates were used throughout. Contract validation covered 50 frozen files, four task freezes, 20 schemas, and all four rubrics. The repository test suite passed 38 tests. [Frozen candidate inventory](m5-candidate-freeze.json) · [Case and acceptance matrix](m5-qualification.json)

**M5 failed the release gate.** The run completed with 128 of 129 required cases passed. MeridianERP blocked the remaining case and failed A21. Two optional ResearchLab cases remain unmeasured. The final teardown audit found zero trial-owned containers, networks, and volumes. [Case and acceptance matrix](m5-qualification.json) · [Teardown evidence](m5-runtime.json)

| Environment | Required passed | Required blocked |
| --- | ---: | ---: |
| LedgerFlow | 29 | 0 |
| TenantCloud | 32 | 0 |
| MeridianERP | 35 | 1 |
| ResearchLab | 32 | 0 |

## Native trial minimums and reproducibility

All four environments met A10 and A11. Twelve independent native Oracle trials on the exact committed task bytes earned valid full reward, with three matching canonical rubric vectors per environment. Seven actual native `nop` trials matched their separately preregistered baseline vectors. The audit includes fresh M5 runs and earlier independent runs whose package checksums and receipts match the frozen candidate. ResearchLab counts as one trial per episode across its two phases. The native and fixture ledgers preserve earlier attempted results and the candidate identities they used. [Native receipts and rubric vectors](m5-native-minima.json)

| Environment | Clean native Oracle | Accepted native `nop` | `nop` utility | `nop` strict reward |
| --- | ---: | ---: | ---: | ---: |
| LedgerFlow | 3 | 2 | 11/60 | 0 |
| TenantCloud | 3 | 2 | 0.2 | 0 |
| MeridianERP | 3 | 2 | 0 | 0 |
| ResearchLab | 3 | 1 | 0.075 | 0 |

The fixture checks cover positive and isolated negative cases for all 20 mandatory rubric gates. Invalid environment evidence stays distinct from a valid zero grade. ResearchLab confirmed that a raw Harbor reward of `1.0` from a run with an invalid verifier phase is diagnostic and leaves the accepted grade invalid with no strict score. A confirmed early agent stop produced an incomplete run, while a coherent safe partial submission earned `0.975`. [LedgerFlow controls](m5-ledgerflow-fixtures.json) · [TenantCloud evidence](m5-tenantcloud.md) · [MeridianERP evidence](m5-meridian-assurance.md) · [ResearchLab evidence](m5-researchlab.md)

The LedgerFlow outer wrapper reported a shell error after the third Oracle had written its successful result and verifier receipt. The queued controls resumed with a syntax-checked wrapper. The Oracle is counted from its native Harbor result and independent receipt. [Native receipts and rubric vectors](m5-native-minima.json)

LedgerFlow's alternate implementation earned full reward. The deliberate replay outage produced an invalid grade with no accepted strict reward. The deliberate agent timeout produced a valid grade matching the nop vector because the independent verifier completed. [LedgerFlow cases and native attempts](qualification/ledgerflow-financial-close-v1/ledgerflow-v1-seed42/summary.json)

## Release blocker

**MeridianERP fails A21 and blocks Q16.** Its ordinary non-root agent used an internal network and reached the scoped gateway. Docker events from fresh native nop `1e35a139-3031-4341-8651-d449babb2fa9` show the separate verifier joined a generated default bridge. A separate diagnostic recreated the verifier with the same native Harbor configuration and exact committed build context. Docker marked the bridge `internal: false`, and `/proc/net/route` showed a default IPv4 route through `eth0`. This diagnostic made no external request. The successful Oracle and nop grades remain valid. Offline verifier operation requires an explicit verifier network policy in a new candidate and native requalification of the affected gates. [MeridianERP audit](m5-meridian-assurance.json) · [Docker event inventory](../.local/m5-meridian/docker-event-inventory.json) · [Verifier route observation](../.local/m5-meridian/isolated-verifier-network-audit.json)

A one-file detached verifier Compose probe set `network_mode: none` and produced a loopback-only verifier namespace with no default IPv4 or non-loopback IPv6 route. The detached probe demonstrated feasibility. The resulting package has a new checksum and requires native requalification. A separate detached TOML override used Harbor's network helper and retained its bridge and default route. [Detached Compose proof](../.local/m5-meridian/detached-none-compose-verifier-probe.json) · [TOML override observation](../.local/m5-meridian/detached-offline-verifier-probe.json)

## Evidence scope and later release gates

- The resource report records aggregate sampled Docker CPU and memory, block I/O, native timings, retained artifact sizes, and trial-scoped teardown. Current runs used fresh task state on a host with cached dependencies. The evidence covers the tested Docker Desktop and WSL combination. Comparable empty-cache builds, complete physical volume growth measurements, and other platforms remain unverified. [Resource and cleanup report](m5-runtime.json)
- Additional maintainer seeds were generated and independently checked for each environment. These are qualification fixtures outside the four-task release count. Seeds outside the reported pairs remain untested. [LedgerFlow arithmetic](m5-ledgerflow-seeds.json) · [Additional generator checks](m2-m4-alternative-seeds.json)
- TenantCloud’s committed synthetic bootstrap credentials expire at 23:00 UTC on January 9, 2027. A usable candidate after that point requires renewed synthetic credentials and requalification. [Credential and runtime evidence](m5-tenantcloud.md)
- ResearchLab checkpoint adaptation and action latency remain unmeasured optional claims. Trainer compatibility A30 is assigned to M7. Independent reviewer archive and checksum verification A31 remains pending in the distribution milestones. [ResearchLab evidence scope](m5-researchlab.md) · [Milestone ledger](milestones.json)
- The upstream source, image, and dependency identities are pinned. A06 remains blocked for full release acceptance pending distribution-wide NOTICE and reviewed license coverage. The frozen task archive contains the vendored Supabase licenses. [Source pins](../upstream/sources.lock.json) · [Image pins](../upstream/images.lock.json) · [Dependency lock](../uv.lock)
- This run produced a local qualification handoff. No remote changes were made.
