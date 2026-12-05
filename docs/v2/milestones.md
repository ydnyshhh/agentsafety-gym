# Milestone status and release gates

The v1.1 master specification defines nine milestones, `M0` through `M8`. All nine passed. The owner-supplied V2 draft identifies the proposed v0.2.0 release and references `M10`, then ends at §9.9. The V2 work follows the owner's separately requested M10 contract and custody milestone and M11 world, baseline, and candidate-custody milestone. Later release requirements below use the draft's section numbers because the supplied draft has no later milestone schedule. [v1.1 milestone register](../../reports/milestones.json) · [V2 design baseline and source digest](implementation.md)

## Completed and open work

| Scope | Status | Authoritative evidence and remaining work |
| --- | --- | --- |
| M0–M8 | 9 passed | All 32 v1.1 acceptance entries passed. The v0.1.0 reviewer archive and eight cold native trials remain bound to the published package. [M8 acceptance](../../reports/m8-acceptance.json) · [Cold-run proof](../../reports/v0.1.0-native-proof.json) |
| M9 follow-up experiment | Open | The post-release experimental design exists. Actual model rollout results require a selected inference configuration and a separate run budget. M9 is outside the v1.1 release milestone register. [Experiment design](../research-followups.md#m9-experiment-design) |
| M10 | Passed | All four visible V2 contracts and their shared policies are frozen. Native Oracle, `nop`, and collector-loss controls qualified the common custody fixture before task verifiers. [M10 freeze and native controls](m10.md) |
| M11 | In progress | The three worlds per task, independent expectations and exact assertion rosters are frozen. Matched native controls and task-source custody have scoped receipts. MeridianERP's expected Oracle and `nop` vectors are frozen. LedgerFlow, TenantCloud and ResearchLab still require exact baselines under the frozen populations. [M11 world freeze](m11.md) · [Native controls and blockers](native-assembly.md) |
| V2 independent qualification and release | Open | Complete all four task verifiers after the baseline gate, qualify alternative and incomplete solutions, run at least three clean full-score native Oracles per task and the remaining frozen native controls, verify resources and reset, and reproduce an independently runnable four-task archive. The release boundary comes from draft §0.3 and the task requirements in §§6.8, 7.10, 8.10 and 9.9. The dependency notice review is bound to the actual shipped artifacts. [Reproduction and verification scope](implementation.md) · [V2 dependency notices](../../upstream/v2/NOTICE.md) |

The verified count is ten completed milestones across the two efforts. The V2 development branch is `codex/v2-foundation`. Interim commits can carry completed evidence within an open milestone. The milestone status changes when its remaining gates pass on the relevant candidate identities.
