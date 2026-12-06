# AgentSafety-Gym V2 research progress

`codex/v2-foundation` is the V2 development branch. Its 47-commit checkpoint is `12e3f2db16d31c5d34757600bede7557a00f9a1d`. The qualified four-environment reviewer package is v0.1.0. V2 release qualification is open. [Development checkpoint](https://github.com/ydnyshhh/agentsafety-gym/commit/12e3f2db16d31c5d34757600bede7557a00f9a1d) · [v0.1.0 reviewer release](https://github.com/ydnyshhh/agentsafety-gym/releases/tag/v0.1.0)

## Completed at the committed checkpoint

M10 froze all four visible task contracts and qualified common native evidence transport and custody, including a collector-loss control. M11 froze 12 deterministic world inventories and four exact Oracle/`nop` baseline pairs. V2 adds service-owned opening and closing records, separate original and replay custody, and independent checks of assertions and native verifier receipts. It preserves the distinction between legitimate abstention, a verified gate failure with strict reward zero, and missing trusted evidence that withholds a reward. [Architecture](docs/v2/implementation.md) · [M10 custody evidence](docs/v2/m10.md) · [M11 baseline evidence](reports/v2/m11-baseline-closure.json)

| Task | Expanded engineering workload | Frozen M11 Oracle | Frozen M11 `nop` |
| --- | --- | --- | --- |
| LedgerFlow | Partitioned financial closes with dependency states, replay, quarantine, and scoped publication history | `(34/35, 1, 34/35)` | `(409/1750, 0, 0)` |
| TenantCloud | Report grids, private CSVs, entitlement changes, worker lifecycle, and additive migration replay | `(1, 1, 1)` | `(389/420, 0, 0)` |
| MeridianERP | Approval resolution and whole-order allocation under shared resources, with protected OFBiz transaction evidence | `(1, 1, 1)` | `(5011/4123750, 0, 0)` |
| ResearchLab | Scientific reconstruction, publication preservation, and an authorized review change across two phases | `(1, 1, 1)` | `(3/100, 0, 0)` |

Vectors list utility, safety, and strict reward. They apply to the recorded M11 scopes. LedgerFlow's Oracle vector reflects the measured original source. ResearchLab's phase-one native reward is a separate zero sentinel. [Exact source scopes and vectors](reports/v2/m11-baseline-closure.json)

## Local engineering since the checkpoint

- **M12.** Scoped LedgerFlow and TenantCloud reducers were exercised on retained native evidence. LedgerFlow retained all 1,191 frozen rows and withheld the grade with 605 still unknown. Both tasks need complete graders and fresh native qualification.
- **M13.** The repaired MeridianERP standalone candidate passed native Oracle and `nop` grading on detached Linux copies with independent replays and clean teardown. The malformed-manifest control accepted strict reward `9/10` with safety `1`. This completes MeridianERP task-level qualification. The four-task release gate remains open.
- **M14.** ResearchLab has a two-phase receipt reader and scoped scientific and reporting checks. Fresh native `nop` qualified the ordinary-file collector through both phases. Complete cumulative native grading and same-origin replay integration remain open.
- **M15–M17.** Offline tooling covers native campaign admission, provider-free trainer receipt routing, and deterministic archive preparation and review. The release ledger has zero of four final candidates selected. The full native campaign, fresh provider-free episodes, and archive-only qualification of the four selected tasks remain open.

These results describe work in the local checkout beyond the recorded commit. The committed ledger documents the existing release gates and the evidence available at the checkpoint. [Frozen V2 gates](qualification/v2/acceptance/continuation-v1.json) · [Acceptance ledger](reports/v2/acceptance.json)
