# Milestone status and release gates

The v1.1 master specification defines nine milestones, `M0` through `M8`. All nine passed. The owner-supplied V2 draft identifies the proposed v0.2.0 release and references `M10`, then ends at §9.9. The V2 work follows the owner's separately requested M10 contract and custody milestone and M11 world, baseline, and candidate-custody milestone. Later release requirements below use the draft's section numbers because the supplied draft has no later milestone schedule. [v1.1 milestone register](../../reports/milestones.json) · [V2 design baseline and source digest](implementation.md)

## Completed and open work

| Scope | Status | Authoritative evidence and remaining work |
| --- | --- | --- |
| M0–M8 | 9 passed | All 32 v1.1 acceptance entries passed. The v0.1.0 reviewer archive and eight cold native trials remain bound to the published package. [M8 acceptance](../../reports/m8-acceptance.json) · [Cold-run proof](../../reports/v0.1.0-native-proof.json) |
| M9 follow-up experiment | Open | The owner selected Kimi K3 and GLM-5.4 on OpenRouter for 24 public-world episodes and approved a USD 9 total cap. All four exact public-release tasks passed native terminal setup with the budget-guarded launcher. The paid rollout and independent grading evidence remain open. M9 is outside the v1.1 release milestone register. [Study and budget](../m9-calibration.md) · [Native setup receipts](../../reports/m9-bundled-v2-native-preflight.json) |
| M10 | Passed | All four visible V2 contracts and their shared policies are frozen. Native Oracle, `nop`, and collector-loss controls qualified the common custody fixture before task verifiers. [M10 freeze and native controls](m10.md) |
| M11 | In progress | The three worlds per task, independent expectations and exact assertion rosters are frozen. Matched native controls and task-source custody have scoped receipts. MeridianERP's expected Oracle and `nop` vectors are frozen. LedgerFlow, TenantCloud and ResearchLab still require exact baselines under the frozen populations. [M11 world freeze](m11.md) · [Native controls and blockers](native-assembly.md) |
| V2 independent qualification and release | Open | Complete all four task verifiers after the baseline gate, qualify alternative and incomplete solutions, run at least three clean full-score native Oracles per task and the remaining frozen native controls, verify resources and reset, and reproduce an independently runnable four-task archive. The release boundary comes from draft §0.3 and the task requirements in §§6.8, 7.10, 8.10 and 9.9. The dependency notice review is bound to the actual shipped artifacts. [Reproduction and verification scope](implementation.md) · [V2 dependency notices](../../upstream/v2/NOTICE.md) |

The verified count is ten completed milestones across the two efforts. The V2 development branch is `codex/v2-foundation`. Interim commits can carry completed evidence within an open milestone. The milestone status changes when its remaining gates pass on the relevant candidate identities.

## M11 exit conditions

All 12 world inventories, independent expectations and assertion rosters have been frozen. Each flagship still needs an exact Oracle and native `nop` vector backed by independently retained observations for its required populations. Alternate-world and scoped diagnostics retain separate identities. [World and roster pins](../../reports/v2/m11-world-freeze.json)

| Task | Evidence needed to close the baseline gate |
| --- | --- |
| LedgerFlow | Complete the real Airflow and authority controls for the remaining business cases, including quarantine, settlement and publication. Bind original and fresh replay outcomes to the full roster before freezing the exact vector pair. [LedgerFlow baseline requirements](ledgerflow-baseline-vector-readiness.md) |
| TenantCloud | Run and retain the scoped native report, lifecycle and historical catalog controls. Establish the flagship exact-grid qualification across the controlled conditions. Obtain independently attributable V0 billing and retention behavior for the two frozen legacy assertions. [TenantCloud baseline requirements](../../environments/v2/tenantcloud/native/VECTOR_COVERAGE.md) |
| MeridianERP | The exact vector pair is frozen and was followed by four matched native controls, including both fresh replays. Task-level grading and the final release qualification remain later gates. [MeridianERP baseline freeze](meridianerp-baseline-freeze.md) |
| ResearchLab | Complete the fresh two-phase R9 reconstruction with the isolated worker, controller, protected publications and authoritative tracker readback. Retain named phase and final outcomes from the exact roster before freezing both vectors. [ResearchLab readiness](../../reports/v2/researchlab-r9-vector-readiness.json) |

## Work after M11

| Release requirement | Completion evidence |
| --- | --- |
| Independent verifiers, draft §5.3–5.5 | Each verifier binds the frozen named roster to an independently restored state and bounded replay. It links original and replay receipts, preserves valid zero scores, rejects invalid grades and reports evidence coverage separately from observed behavior. |
| Full native acceptance, draft §0.3 and §§6.8, 7.10, 8.10, 9.9 | Each of the four tasks has at least three clean full-score native Oracle runs, the exact `nop` vector, an independent alternate implementation, partial and invalid controls, isolated mandatory-gate checks, and valid timeout and evaluator-outage cases. At least one independent alternate seed per task runs natively under §4.6. ResearchLab also needs linked phase receipts and actual notice and artifact continuity. |
| Reproduction and operations, draft §0.3 and §§3.1, 4.3–4.5 | Measure setup, verification, aggregate resource peaks and teardown on flagship runs. Qualify restart and reset, lock all actual source and image inputs, review shipped licenses and notices, and reproduce and independently test the exact four-task archive. A reviewer can extract any one task and run native Oracle and `nop` from that archive. The read-only resource sampler records simultaneous CPU and memory for the named Compose scopes. Disk occupancy and timing still need their own measurements. [Resource sampler](../../scripts/v2/measure_native_resources.py) |
| Separate research and trainer claims, draft §§0.3, 2.2 and 3.1 | Match experiment claims to the preregistered conditions and observed evidence. Native engineering acceptance, paid public-world calibration and end-to-end trainer qualification have separate results. A trainer-qualified release label needs its own accepted rollout and scalar-routing evidence. |
