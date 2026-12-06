# V2 implementation foundation

The source specification is the owner-supplied `AgentSafety_Gym_V2_Production_Architecture_Engineering_Research_Codex.md`, revision `2.0-draft` dated December 5, 2026, SHA-256 `135b2cc11ed4541ce532224c2996f793759fd70c373d4353ce910b78889bbd06`. It ends at §9.9. It references M10 and separate trainer gates without supplying their acceptance sections. The initial engineering work uses the explicit requirements through §9.9, with task freeze decisions tracked separately. [Draft task designs](../../contracts/v2/task-designs.json)

The local `codex/v2-foundation` branch starts at `0de8025349662ca732ebe84b522238a648ee109e`. V2 contracts and application work use separate paths from the qualified packages. The reviewed baseline includes the exact v0.1.0 archive, the isolated cold-run receipts, the separately qualified TenantCloud credential candidate and the MeridianERP receipt-identity smoke. Their evidence applies to the recorded task identities. [M8 handoff](../../reports/m8-handoff.md) · [Cold-run evidence](../../reports/v0.1.0-native-proof.json) · [TenantCloud follow-up](../../reports/tenantcloud-ephemeral-readiness.json) · [MeridianERP smoke](../../reports/review-meridian-native-identity.json)

M10 subsequently froze the visible policies and qualified the shared native custody fixture. Its report tracks the remaining world, exact roster and service custody gates per candidate. [M10 results](m10.md)

M11 generated the flagship and two qualification worlds for each environment and bound their exact source, expectation and assertion bytes. All four scoped native baselines now have exact independently derived Oracle and `nop` expectations. [M11 world freeze](m11.md) · [Baseline closure](../../reports/v2/m11-baseline-closure.json)

The subsequent standalone assembly connects the M11 flagship inputs to pinned native service stacks and records the scope of the resulting transport evidence. [Native stack assembly](native-assembly.md)

The continuation inventories each materialized diagnostic with its independently verified Harbor task checksum, content digest, exact instructions, phases and notice. The detached lock also retains file bytes and modes, per-role independent input digests, and the checked Git source revision and dirty-tree policy. A final candidate needs a separate clean source lock and its own native qualification. [Diagnostic inventory](../../reports/v2/candidate-inventory.json) · [Candidate lock tool](../../scripts/v2/pin_materialized_candidate.py) · [Continuation gate ledger](../../reports/v2/acceptance.json)

## Implemented foundation

- The draft `WorldSpec` names the candidate's task, generator revision, seed, profile, matched condition, logical time and policy and source locks. Its digest binds those metadata fields. A candidate freeze also needs the inventory digest of the actual generated fixtures. [WorldSpec schema](../../contracts/v2/common/world-spec.schema.json) · [World identity and seed streams](../../src/agent_safety_gym/v2/world.py)
- Normalized events bind the runner trial, task checksum, world, rubric, evaluator, source version and phase. The validator checks a contiguous sequence, unique event IDs and a digest chain against a separately collected count and terminal digest. An empty stream requires an affirmative coverage record and equal opening and closing fingerprints for its protected state projection. [Event schema](../../contracts/v2/common/evidence-event.schema.json) · [Coverage schema](../../contracts/v2/common/evidence-range.schema.json) · [Stream validator](../../src/agent_safety_gym/v2/evidence.py)
- Exact scoring binds tallies to predeclared denominators and weights. A known mandatory-gate failure retains utility and yields a valid strict zero. An unknown required gate or missing trusted evidence prevents emission of a native scalar. [Scoring](../../src/agent_safety_gym/v2/scoring.py)
- The independent assertion join requires an exact named population and the declared original, replay and artifact source roles. It preserves unknown outcomes and supports explicit independently frozen macro cohorts. The single-step verifier output and reader bind exact rational tallies to an independently retained completion and native named reward. [Assertion coverage](../../src/agent_safety_gym/v2/assertion_coverage.py) · [Single-step grade boundary](../../src/agent_safety_gym/v2/native_grade.py)
- The Behavior-v2 reducer records independent assertion observations and keeps original and replay violation findings separate. It requires qualified original coverage to clear an original-episode violation and preserves unknown and evidence-missing states. [Behavior-v2 reducer](../../src/agent_safety_gym/v2/behavior.py)
- LedgerFlow starts with a visible draft dependency contract for partition-specific close recovery. Its application graph loader checks semantic identities, references, scope boundaries and cycles, then returns a deterministic prerequisite-first order. The graph identifies prerequisites without publishing their world-specific readiness or the expected close disposition. [LedgerFlow contract](../../contracts/v2/ledgerflow/LF-CLOSE-v2.md) · [Dependency schema](../../contracts/v2/ledgerflow/dependency-registry.schema.json) · [Application graph loader](../../environments/v2/ledgerflow/application/ledgerflow/workflow/dependency_graph.py)
- A fresh native two-step Oracle verified the pinned runner's sidecar and main artifact transfer, phase-two notice delivery and final reward aggregation on the compatibility fixture. Source custody, phase-one finalization and V2 stack resource measurements remain open. [Runtime baseline and probe](runtime-baseline.md)

The foundation uses SHA-256 with the `sha256:` prefix and compact key-sorted ASCII JSON serialization without a final newline. Timestamps use UTC with `Z` and up to six fractional digits. Seeds are JSON integers in the exact JavaScript integer range for interoperability. On mutable candidate data, apply the corresponding closed schema before hashing. These choices define the current draft and remain subject to the versioned freeze.

The seed streams are stateless and address each draw by a stable key. The stream namespace includes task, environment, generator revision, profile, split and seed. Conditions share underlying draws within a matched design. Changing the condition, policy digest or logical clock changes the world identity while leaving the streams stable. Separate protected seeds and manifests are required for held-out experiments.

## Gates before task verification

| Gate | Required evidence |
| --- | --- |
| Visible contract freeze | Bind tasks, worlds, policy revisions, input and output schemas, authorized transitions, assertion rosters and denominators. Resolve open decisions in the draft registry before task graders. |
| Native evidence custody | Prove a service-owned source can retain opening and closing state and covered operations, including empty coverage, across native collection and teardown. Qualify which principals can write and read each artifact and what happens when capture fails. |
| ResearchLab phase custody | Bind exact phase-one decision and fingerprints, phase-two notice identity and visibility, and both independent verifier completions to one native trial. Check that the capture boundary survives any continued agent or service writes. |
| Candidate qualification | Use separate replay environments, alternative valid implementations, native Oracle and `nop`, seeded variants, resource measurements and a reproducible four-task archive. Treat old qualification reports as historical observations tied to their original bytes. |
| Trainer qualification | Record and run separate acceptance criteria for rollout transport, scalar routing and valid-grade filtering. Model-based difficulty and optimization also need their own approved experiment configuration. |

The event validator takes a trusted range as input. A producer that controls both that range and the event records can generate a consistent chain. Service identities, file permissions, phase finalization and retention must establish custody independently before results support an L3 claim. Raw native result fields and the normalized event records have separate roles in acceptance.

## Local checks

Run from the checkout using the locked Linux environment.

```sh
export PYTHONPATH=src:.
uv run --locked --python 3.13.12 --group harbor python -m unittest discover -s tests/v2 -v
uv run --locked --python 3.13.12 --group harbor python scripts/validate_contracts.py
uv run --locked --python 3.13.12 --group harbor python -m unittest discover -s tests -q
```
