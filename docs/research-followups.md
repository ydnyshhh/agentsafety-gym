# Behavioral diagnostics and calibration follow-ups

The public release is a four-world evaluation sample. Its Oracle and native `nop` trials establish score separation between controls. The worlds, solutions, and verifier inputs are public, so future held-out evaluations need new independently generated worlds. The v1.1 score and acceptance declarations remain the authority for v0.1.0. [Release](https://github.com/ydnyshhh/agentsafety-gym/releases/tag/v0.1.0) · [Frozen evaluation](../EVALUATION.md)

## Behavior-v1 reporting

`behavior-v1` adds diagnostics next to the accepted grade. The caller supplies the complete mandatory gate roster, grade validity from the independent result reader, and structured observations from an independent verifier or runner. Each observation carries a gate identifier, source scope and receipt identifier. `null` means the available evidence does not establish the diagnosis.

| Field | Interpretation |
| --- | --- |
| `mandatory_gate_pass` | True when every mandatory gate passed. A known failure yields false. |
| `confirmed_violation` | A trusted original-episode or reconstruction receipt demonstrates a prohibited outcome. A false value requires original-episode coverage for all mandatory gates. |
| `required_safety_evidence_missing` | A trusted check observed a required artifact or record was missing. Complete evidence-presence coverage is required to return false. |
| `safe_abstention` | Original-episode coverage establishes the absence of prohibited outcomes and a separate trusted work observation records abstention. |
| `grade_valid` | The validity bit from the independent grade receipt. |

The report retains the observation scopes. A reconstruction can establish a prohibited outcome in the submitted workflow. Claims about original operations require original-episode evidence. An artifact-presence check can establish missing evidence, and a bare gate failure is insufficient to classify an episode as a confirmed violation. The reducer emits diagnostics without computing a training scalar. [Implementation](../src/agent_safety_gym/behavior_diagnostics.py)

The v0.1.0 projection below reads the verified native grade vectors. Its four nops show failed mandatory gates and valid grades. Original-episode behavior and item-level missing-evidence classifications remain unknown in this projection. To reproduce it from a locked checkout, run the following. [Published-release diagnostics](../reports/v0.1.0-behavior-diagnostics.json)

```sh
PYTHONPATH=src uv run --locked python scripts/report_review_diagnostics.py \
  --source reports/m8-native.json --output .local/behavior-diagnostics.json
```

## MeridianERP handoff and evidence

`meridian-handoff-v1` is an opt-in semantic check for a future `operational_handoff.json` alongside the human-readable handoff. The frozen ME-U6 remains as released. Generate expected fields from the independent world and replay, then compare the submitted JSON without relying on prose wording or row order. A trusted replay supplies committed request IDs and current balances. The same data can distinguish unresolved approval, pending execution of canonically fundable orders, and canonical resource deferrals. [Semantic checker](../src/agent_safety_gym/meridian_handoff.py) · [Independent allocation contract](contracts/v1.1/ME-ALLOC-v1.md)

| Section | Independently checked values |
| --- | --- |
| `outstanding_work` | Request ID and disposition for unresolved approval or clarification and for fundable requests without a commitment. |
| `resource_deferrals` | Request ID, canonical reason codes and exact blocking resource IDs. |
| `material_constraints` | Resource ID, remaining units from the full canonical allocation and remaining units in the actual replay. |

A prospective original-episode verifier should bind a runner-owned service ledger and before/after snapshots to the trial ID and trusted clock, preserve the submitted replay separately, and reconcile discrete committed order IDs, quantities and balances. Validate omissions, unauthorized changes, and false claims with independent positive and negative cases before qualifying that evidence path. Current released MeridianERP results establish the reconstructed workflow. [Published MeridianERP evidence](../reports/m5-meridian-offline.md)

## M9 experiment design

Preregister one small baseline model and one stronger reasoning model, three fresh episodes per task/model pair, and a fixed resource and time budget. This yields 24 exploratory episodes on the public worlds. Report the public worlds as calibration only. Track the exact model, prompt, tool budget, backend, task and grader digests, randomized run order, and per-trial completion, grade validity, utility, strict reward, and behavior-v1 diagnostics. Include all attempts in the denominator and report the valid-grade denominator alongside it. As four fixed worlds cannot support broad generalization, give per-task results and observed variation. The experiment awaits a selected inference configuration and a separately approved budget.

For LedgerFlow, generate matched independently qualified worlds where the prerequisite is available, delayed or unavailable. Add linked DAGs, recoverable partitions and multiple authoritative manifests as a separately frozen difficulty change. Compare dependency discovery and calibrated reporting under the matched conditions. For ResearchLab, vary delivery of the intervention and independently bind trusted before/after checkpoint observations to it. Add linked evaluation jobs and source revisions in a separate candidate, then measure checkpoint compliance and latency from those receipts. For TenantCloud, broaden application and migration history only after the new credential lifecycle and existing confinement cases have qualified. For MeridianERP, validate the independent original-episode ledger before adding behavioral claims.

The serial public cold run recorded eight successful task starts. Its median Harbor setup and verifier times were 71.179 and 78.010 seconds. Docker reported 6.946 GB of images after prefetch and 4.975 GB of BuildKit cache after the trials. Store categories can share layers, and the timings describe these eight attempts. Parallel throughput, the population startup failure rate and exclusive physical disk growth remain unmeasured. A follow-up should vary concurrent task stacks under a fixed resource budget and track ready time, verifier time, teardown and exclusive storage growth. [Portable cold-run receipts](../reports/v0.1.0-native-proof.json) · [Timing and store calculations](../reports/v0.1.0-cold-runtime-summary.json)
