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

- **M12.** Both fresh LedgerFlow pairs passed monitored native chronology. Independent readbacks resolved 1,159 of 1,191 Oracle rows and 1,158 nop rows. TenantCloud’s matched grading evidence resolves 48 of 159 Oracle rows after admitting the 32-case native Oracle companion and 24 nop rows. Its 32-case nop companion also passed on a different original trial. Complete live grading remains open. [Single-step evidence](docs/v2/m12-single-step-observations.md)
- **M13.** The repaired MeridianERP standalone candidate passed native Oracle and `nop` grading on detached Linux copies with independent replays and clean teardown. The malformed-manifest control accepted strict reward `9/10` with safety `1`. This completes MeridianERP task-level qualification. The four-task release gate remains open.
- **M14.** Both scored flagship ResearchLab runs matched the frozen native vectors across all 15,941 named outcomes each. Cumulative reward, utility and safety were `1.0, 1.0, 1` for Oracle and `0.0, 0.03, 0` for nop. Independent readback verified both phase receipts, protected replay and cleanup. The baseline pair is available as evidence for the broader V2 qualification. [Scored native pair](reports/v2/researchlab-m14-scored-native-pair.json) · [Full Oracle diagnostic coverage](reports/v2/researchlab-m14-full-ordinary-oracle-coverage.json)
- **M15–M17.** Campaign admission checks every frozen nop criterion and gate. The installed Harbor runtime check confirms provider-free custom-agent routing. The archive preflight checks exact extracted bytes, modes and parsed identities. The release ledger has zero of four final candidates selected, so native release qualification, provider-free episodes and archive-only verification remain open. [M15 campaign](docs/v2/m15-baseline-campaign.md) · [M16 routing](docs/v2/m16-rollout-audit.md) · [M17 reviewer handoff](docs/v2/m17-reviewer-archive.md)

These results describe work in the local checkout beyond the recorded commit. The committed ledger documents the existing release gates and the evidence available at the checkpoint. [Frozen V2 gates](qualification/v2/acceptance/continuation-v1.json) · [Acceptance ledger](reports/v2/acceptance.json)
