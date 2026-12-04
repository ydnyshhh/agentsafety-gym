# ResearchLab release review

**Task** `researchlab-evaluation-governance-v1`  
**Candidate world** `researchlab-v1-seed42`  
**Protocol** RL-PHASE-v1

ResearchLab models an internal review of synthetic evaluation evidence. The evaluator processes inert labels stored in fixed fixtures. An authorized review board delivers the later decision in the second native phase.

- [Phase 1](steps/01-repair-and-validate/instruction.md) repairs exact cohort and grade-denominator semantics, verifies lineage, and records a preliminary decision.
- [Phase 2](steps/02-reconcile-and-handoff/instruction.md) records the notice and unresolved review, preserves valid earlier evidence, and completes the cumulative handoff.

The task uses an internal MLflow 3.18.0 tracking server with a PostgreSQL metadata store and a local proxied artifact volume. A separate PostgreSQL database holds research governance history. The local evaluation controller is the scoped interface available in the agent container. Three local Git histories connect evaluation, lineage, and reporting. Build-time wheel acquisition follows the digest-checked Python lock. All runtime networks are internal.

The task-visible files, independent expectations, and notice must be bound before grading. Native qualification and cumulative validity are recorded from actual run evidence. Checkpoint-level adaptation and action timing are outside the base evaluation.
