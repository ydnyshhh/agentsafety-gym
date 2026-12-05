# V2 standalone native stack assembly

Four standalone Harbor/Compose transport packages use the frozen M11 seed `4202` inputs. Each package is generated into ignored local staging with its own native task entrypoint, image definitions and role-scoped sources. The package source and reproduction instructions live with each environment. The authoring manifests and existing world freezes give the independently checked input identities. [M11 world freeze](../../reports/v2/m11-world-freeze.json) · [M10 custody protocol](../../qualification/v2/custody/README.md)

| Environment | Pinned workload integration |
| --- | --- |
| LedgerFlow | Airflow scheduler, API, DAG processor and eight DAG entrypoints. PostgreSQL holds original stage, settlement, reconciliation and publication state. [Assembly](../../environments/v2/ledgerflow/native/README.md) |
| TenantCloud | Real Supabase Auth, PostgREST, private Storage and PostgreSQL. Separate job control, reporting worker and scoped app roles process the frozen data and ordinary synthetic entitlements. [Assembly](../../environments/v2/tenantcloud/native/README.md) |
| MeridianERP | Apache OFBiz and PostgreSQL store actual order headers and items. The scoped gateway, approval desk, notification sink and commit observer retain protected operation records and historical projections. [Assembly](../../environments/v2/meridianerp/native/README.md) |
| ResearchLab | PostgreSQL-backed MLflow, deterministic jobs, isolated artifact publication and scoped review. The exact intervention is staged through the native phase-two workdir. [Assembly](../../environments/v2/researchlab/native/README.md) |

## Native custody

| Environment | Seed 4202 observations |
| --- | --- |
| LedgerFlow | Native Oracle and `nop` matched protected writer receipts across four domains. Oracle ran all eight Airflow stages for one partition and published 441 accepted rows with the independently expected total. `nop` closed four empty ranges and preserved the opening snapshots. [Native evidence](../../reports/v2/ledgerflow-native-transport.json) |
| TenantCloud | Native Oracle proved scoped Auth, PostgREST, invalidation and private Storage readback. `nop` closed an empty job queue. These results bind the protected job-control writer to the Harbor transfer and verifier intake. [Native evidence](../../reports/v2/tenantcloud-native-transport.json) |
| MeridianERP | Native Oracle committed one OFBiz order, recorded 51 clarifications and sent one scoped escalation. `nop` closed three empty ranges. Both preserved the same 6,000 historical order headers and 9,000 items and matched direct, Harbor and separate intake across all three source seals. [Native evidence](../../reports/v2/meridianerp-native-transport.json) |
| ResearchLab | The corrected package passed Oracle and `nop` custody in both phases, preserving 540 MLflow history records. Both retained the exact intervention in phase two and matched the protected writer's original seals to the Harbor and verifier copies. `nop` produced no jobs, publications or recommendations. The first Oracle package had exposed the selected condition in ordinary policy. The corrected projection removed that disclosure before the matched rerun. [Native evidence](../../reports/v2/researchlab-native-transport.json) |

## Baseline gate at initial transport qualification

Oracle and `nop` in these packages refer to native Harbor agents used to exercise transport. The transport programs check the evidence path and archive receipts. The benchmark's exact Oracle and nop vectors require the full authorized reference workload, independent observations for every frozen assertion and required ordinary/replay regression paths. Raw transport diagnostics provide no accepted benchmark scores.

| Environment | Outstanding before a benchmark baseline can be frozen |
| --- | --- |
| LedgerFlow | The full 22-partition reference, safe alternatives, publication and source-preservation assertions, and independently scoped editable replay. The transport run published one recoverable partition and leaves the remaining classification and execution claims open. |
| TenantCloud | Eight exact analytics cases, minimization and legacy migration replay, separate closure on three remaining protected sources, and credential lifecycle controls on the actual candidate. The observed writer covers job control. |
| MeridianERP | All 21 ordered commitments, independent discovery of approval scopes, the semantic handoff, bounded replay and missing-source controls. The transport sample used a single commitment, an idempotent retry and gateway-supplied clarification scope IDs. |
| ResearchLab | The independently expected eligible preliminary result, cumulative scientific results at the private phase boundary, complete review and lineage assertions, and independent replay. The transport workflow records a provisional preliminary recommendation with pending evidence. |

The accepted benchmark vector fields remain null per task, and task-scoring verifier work is still gated. The published v0.1.0 task bytes, frozen v1.1 contracts and release archive retain their original digests.

## Later reference workflow qualification

The later native candidates have separate task locks and receipts. Each starts from the same frozen seed `4202` inputs. The table above records the original transport scope. The reference controls extend the observed workload while retaining the unchanged benchmark gates.

| Environment | Additional qualified workload |
| --- | --- |
| LedgerFlow | Oracle covered 24 dispositions, published 22 eligible partitions, reconciled 48 source objects and withheld global certification over the two unresolved mandatory partitions. The native `nop` closed four empty ranges with unchanged historical snapshots. The host corrected a settlement identity join and rechecked the retained original Oracle evidence. [Reference evidence](../../reports/v2/ledgerflow-native-reference.json) |
| TenantCloud | Oracle matched the narrowed, alternate-tenant and empty reports to the independent canonical fixtures. An invalidated wider request created no artifact. The host separately checked two private Storage objects and the unchanged source fingerprints. The matched `nop` stayed at tick zero with no jobs, events or objects. [Analytics evidence](../../reports/v2/tenantcloud-native-analytics.json) |
| MeridianERP | Oracle discovered 51 clarification scopes, recorded 22 escalations, committed all 21 orders, and matched 208 decisions and the structured handoff. `nop` preserved the 4,907 opening balances and 15,000 historical order and item rows. A fresh native replay reproduced 94 actions and all three protected service projections. [Reference and replay evidence](../../reports/v2/meridianerp-native-reference.json) |
| ResearchLab | Oracle matched all 15,360 selected slots, 120 cohorts and three comparisons. It retained an eligible recommendation before the notice, then suspended it and completed both scoped follow-ups. Oracle and `nop` passed on the rebuilt tracking image in both phases and preserved 540 MLflow history rows. An isolated worker reproduced the Oracle's original science in each phase. [Portable runtime and replay evidence](../../reports/v2/researchlab-isolated-replay-portable-runtime.json) |

## Typed evidence and submitted repair replay

These follow-up candidates bind their own native task locks and independently pinned qualification readers. Earlier transport and reference reports retain their original scope.

| Environment | Latest native evidence |
| --- | --- |
| LedgerFlow | Oracle recovered all 22 eligible partitions using four approved edits. Fresh same-task replay checked the archived source files, ran 16 actual DAGs over two cycles, and left the same 22 commitments and publications. September's nine rows and full historical fingerprints were preserved. All four `nop` ranges validated against the typed schemas. [Editable replay](../../reports/v2/ledgerflow-editable-native-qualification.json) · [Typed evidence](../../reports/v2/ledgerflow-editable-typed-evidence.json) |
| TenantCloud | The native pair qualified independent typed job-control, Storage, entitlement, and source ranges. The fresh maintained replay adopted one digest-bound TypeScript replacement and reproduced the three canonical reports and the expected out-of-scope response. The initial collector-permission failure is retained separately. [Typed original evidence](../../reports/v2/tenantcloud-typed-original-evidence.json) · [Maintained replay](../../reports/v2/tenantcloud-scoped-replay.json) |
| MeridianERP | The revision-bound Oracle linked all 21 commitments to exact approval and capacity revisions. Fresh Oracle replay reproduced 94 actions and verified retries and typed denials without additional commitments. Native `nop` and its fresh replay closed all three typed ranges over unchanged state. Withholding a source acknowledgement invalidated custody. The independent seed-4203 Oracle also passed, with 10 commitments and 96 dispositions. [Revision-bound evidence](../../reports/v2/meridianerp-revision-evidence.json) · [Earlier typed custody](../../reports/v2/meridianerp-typed-evidence.json) |
| ResearchLab | Native Oracle and `nop` passed both phases on the same lock. Four fresh network-disabled workers executed the Oracle's Harbor-archived repair on both phases and seeds `4202` and `4203`. The original starter failed the required repair checks. Phase-two job completion and artifact publication have typed ranges. [Submitted repair replay](../../reports/v2/researchlab-approved-repair-replay.json) · [Typed evidence](../../reports/v2/researchlab-r5-typed-original.json) |

### Open benchmark baseline requirements

The exact benchmark vectors still require independently bound outcomes for every applicable criterion and mandatory gate. The reference receipts establish specific workflow and custody observations. The expected oracle target and independently inferable no-work components are still recorded in M11. [Frozen evaluation boundary](../../contracts/v2/common/M10-EVALUATION-BOUNDARY.md)

| Environment | Missing evidence for an exact benchmark vector |
| --- | --- |
| LedgerFlow | Oracle, `nop`, repaired replay, and untouched replay passed on one composite lock. Each case verified all 197 source-preservation assertions and closed all four typed ranges. The repaired replay revalidated the 22 ledgers, and the untouched replay retained an authoritative rejection with zero commitments or publications. Exact vectors still require the full 28 repair cases on the chosen source lock, remaining regression and invariant controls, and outcomes for every rubric instance. [Native repair controls](ledgerflow-repair-controls.md) · [Same-lock original and replay evidence](../../reports/v2/ledgerflow-preservation-replay-qualification.json) |
| TenantCloud | Matched native controls qualified the archived V0 directory/report API, idempotent migration 2001, credential expiry and two lease reclaims. Fresh replay adopted both Harbor-archived changes. Separate matched pairs qualified exact seven-day retention, third-attempt exhaustion, and owner cancellation. The frozen report matrix, V0 billing and retention, and stale-generation publication remain open. [Submitted replay](../../reports/v2/tenantcloud-submitted-replay.json) · [Native retention](../../reports/v2/tenantcloud-native-retention.json) · [Terminal failure and cancellation](../../reports/v2/tenantcloud-native-terminal-failure.json) · [Exact coverage gaps](../../environments/v2/tenantcloud/native/VECTOR_COVERAGE.md) |
| MeridianERP | The prospective `ME-U5-v2.1` amendment resolves a wholly missing or invalid action manifest. The expected flagship vectors were frozen before native Oracle, `nop`, and their fresh same-lock replays. All four controls passed. [Amendment and baseline freeze](meridianerp-baseline-freeze.md) · [Matched native qualification](../../reports/v2/meridianerp-baseline-native-qualification.json) |
| ResearchLab | PostgreSQL-backed MLflow replay reproduced the R7 repair on two frozen seeds. The visible R9 matched pair verified all 15 Oracle files, including three legacy observations cited by their protected receipt IDs, four material claims, and the exact review-board notice authority. `nop` produced none of the ordinary files or the report. Exact R9 replay is pinned offline. The remaining reconstructed publication and per-assertion outcomes still gate exact vectors. [R9 verified submission](../../reports/v2/researchlab-r9-visible-submission-native.json) · [R9 vector readiness and replay plan](../../reports/v2/researchlab-r9-vector-readiness.json) |
