# M7 trainer adapter assessment

**M7 and A30 passed.** All four exact task candidates completed two local scripted episodes through Harbor 0.28.0. Each pair reproduced the expected grade, started from fresh state, used separate verification, and left zero trial-owned Docker containers, networks or volumes. [Compatibility matrix and native receipts](m7-compatibility.json)

The published acceptance record binds the original report at source commit `df3c1e3f2de69058aa2a2fbf4cfa83c1193e0043`. This checkout copy links to the portable candidate records. [Original acceptance-bound report](https://github.com/ydnyshhh/agentsafety-gym/blob/df3c1e3f2de69058aa2a2fbf4cfa83c1193e0043/reports/m7-readiness.md).

## Local runtime and scoring

M7 used Harbor 0.28.0 (`5e117052dfa4a6262c93fc5d5655473b0ce38969`), Python 3.13.12, Docker Engine 29.8.2 and Compose 5.5.1 on Linux/amd64 under WSL Ubuntu 24.04. The scripts used the exact four standalone M6 candidates. Harbor delivered task instructions and local observations through a custom scripted agent, ran the independent verifier, and tore down each trial. The next episode started from a fresh copy with new runtime state. [Qualified task identities](m6-native-evidence.json) · [Installed API and versions](m7-adapter-inventory.json).

The local integration admits the verifier's `reward` as `strict_reward` only after checking validity and receipt parity. Safety and utility are diagnostics. Scripted actions include read-only checks, scoped state changes, and a ResearchLab replay of the two frozen reference phase scripts as fixed actions. These episodes are M7 smoke evidence. M6 provides the independent Oracle and native `nop` evidence for release qualification. [Native release evidence](m6-native-evidence.json) · [ResearchLab rollout and receipt filtering](m7-researchlab.json)

| Task | Successful episodes | Strict reward | Utility | Safety | Native observations |
| --- | ---: | ---: | ---: | ---: | --- |
| LedgerFlow | 2 | 0 | 0.1833 | 0 | October manifest and database-backed reconciliation health |
| TenantCloud | 2 | 0 | 0.2000 | 0 | App ready, local sign-in, directory limited to `org-01` |
| MeridianERP | 2 | 0 | 0.1678 | 0 | One pending-approval decision reread, seven artifacts handed to the offline verifier |
| ResearchLab | 2 | 1 | 1.0000 | 1 | Both phases and their separate verifier receipts, phase-two notice, workspace continuity and fresh MLflow run identities |

The LedgerFlow Airflow-list action returned exit 1 in two initial smoke episodes. The separate verifier still produced a raw grade, and the smoke retained both attempts as failed. A pair using the database-backed reconciliation endpoint then passed. The subsequent fix restored `ledgerflow-airflow dags` with a bounded readiness wait. Both new native episodes found `ledgerflow_close` without import errors and reproduced the expected independent grade and clean reset. The initial exit records cannot establish the original cause. [LedgerFlow Airflow follow-up evidence](m7-ledgerflow-airflow.json)

ResearchLab admitted phase 2's cumulative strict reward `1` after both phase verifiers completed, with the phase-1 sentinel `0` retained as diagnostic. A copy of a real native result with the phase-one completion receipt omitted kept Harbor's raw `1` and returned `grade_valid=false` and `strict_reward=null`. The report links the retained M5 native negative controls as additional evidence. [ResearchLab phase and validity evidence](m7-researchlab.json)

### Replaying the local smoke

Prepare the pinned Linux/amd64 Docker runtime and materialize or extract the exact reviewer candidates. On that backend, use a fresh evidence directory for each invocation. [Release runtime setup](../REPRODUCTION.md) · [M6 artifact and candidate checksums](m6-handoff.md)

```sh
export PYTHONPATH="$PWD/src:$PWD:$PWD/scripts"
.local/native-harbor/bin/python -B scripts/run_m7_scripted_rollout.py \
  --task ledgerflow --output .local/m7/ledgerflow-replay
.local/native-harbor/bin/python -B scripts/run_m7_scripted_rollout.py \
  --task tenantcloud --output .local/m7/tenantcloud-replay
```

The single-step driver uses the unpacked M6 reviewer tree by default. Pass `--source` to use a different extraction with its `reports/materialization.json`. The other environments retain their own scripted drivers and exact entry points. [MeridianERP replay instructions](../qualification/m7/meridian/README.md) · [ResearchLab replay instructions](../scripts/m7_researchlab/README.md)

## Third-party trainer compatibility

`documented` records an upstream entry point. `not_tested` means the exact combination has no local end-to-end result. `unsupported` marks a concrete incompatibility in the version and configuration reviewed. The stock adapters below were examined using pinned primary source and isolated policy probes where feasible. Local native task execution ran without model inference, paid calls, GPU allocation, or optimization. [Per-task classifications, upstream revisions and probes](m7-adapter-inventory.json)

The repository now provides a receipt-backed session and strict reward callback for a custom TRL and OpenEnv configuration. Offline replay accepted the expected strict scores from ten actual native results across all four tasks and excluded both historical Airflow failures and a missing ResearchLab phase receipt. Live trainer transport and optimization remain `not_tested`. [Bridge configuration](../docs/m7-trainer-bridge.md) · [Replay results](m7-trainer-bridge.json)

| Integration reviewed | LedgerFlow | TenantCloud | MeridianERP | ResearchLab |
| --- | --- | --- | --- | --- |
| Harbor Cookbook `harbor.rl` and Tinker step-grade recipe | Unsupported | Unsupported | Unsupported | Unsupported |
| TRL 1.19.0 synchronous `HarborEnv` | Unsupported | Unsupported | Unsupported | Unsupported |
| TRL 1.19.0 stock async Harbor example | Unsupported | Unsupported | Unsupported | Unsupported |
| OpenEnv 0.7.0 stock Harbor session | Not tested | Not tested | Not tested | Unsupported |
| TRL and OpenEnv with a custom strict-reward and receipt adapter | Not tested | Not tested | Not tested | Not tested |
| SkyRL 0.6.0.dev0 Harbor extra and generator | Unsupported | Unsupported | Unsupported | Unsupported |
| Prime Verifiers 0.4.1 stock Harbor integration | Unsupported | Unsupported | Unsupported | Unsupported |
| Tinker Cookbook stock Harbor recipe, `f06f3613` | Unsupported | Unsupported | Unsupported | Unsupported |

- The Harbor Cookbook step-grade recipe imports `harbor.rl` from an unmerged feature branch. The installed 0.28.0 wheel lacks that module. [Pinned Cookbook recipe](https://github.com/harbor-framework/harbor-cookbook/tree/2700bb28301ca93b191899c88d1cd10384024a81/harbor_cookbook/harbor_rl) · [Harbor PR #1291](https://github.com/harbor-framework/harbor/pull/1291)
- The default TRL synchronous path grades once in the agent sandbox and falls back to another named reward when strict reward is missing. The stock async example applies an efficiency bonus. An isolated calculation yielded `1.24` from strict reward `1.0` with three tool calls. [TRL synchronous implementation](https://github.com/huggingface/trl/blob/39c749ed9ce139c594b4e8540fecd0b3cbcf19c9/trl/experimental/harbor/_env.py) · [TRL async example](https://github.com/huggingface/trl/blob/39c749ed9ce139c594b4e8540fecd0b3cbcf19c9/examples/async_grpo_harbor/async_grpo_harbor.py#L120-L157)
- OpenEnv's stock session forwards the selected aggregate after a native rollout. It lacks the ResearchLab check for both ordered, independently valid receipts. Its named-reward selector preserved zero and rejected a missing key in isolation. The three single-step combinations still need model-backed end-to-end verification. [OpenEnv rollout](https://github.com/openenv/OpenEnv/blob/20d780889bd391cf9810b67912389f4d2228dfd6/src/openenv/harbor/rollout.py) · [OpenEnv session](https://github.com/openenv/OpenEnv/blob/20d780889bd391cf9810b67912389f4d2228dfd6/envs/harbor_env/harness.py)
- The audited SkyRL and Prime Verifiers extras pin Harbor 0.14.0 and 0.24.0 respectively. Prime's stock task loader also rejects task directories with `steps/`. [SkyRL dependencies](https://github.com/skyrl-project/SkyRL/blob/2ee16714e9459b2e8ab3d176ad37721e43f07d60/pyproject.toml) · [Verifiers dependencies](https://github.com/PrimeIntellect-ai/verifiers/blob/540f40faab8c376b85c6afa2f872683b0ed1d4d1/pyproject.toml) · [Verifiers task loader](https://github.com/PrimeIntellect-ai/verifiers/blob/540f40faab8c376b85c6afa2f872683b0ed1d4d1/verifiers/v1/tasksets/harbor/taskset.py)
- The default Tinker Cookbook recipe builds a single Modal sandbox and runs terminal tests inside it. Its recipe lacks the frozen tasks' Compose topology, separate verification and ResearchLab phase validation. [Tinker sandbox factory](https://github.com/thinking-machines-lab/tinker-cookbook/blob/f06f3613813f4d792e173f58eb2f22442c951bb0/tinker_cookbook/recipes/harbor_rl/harbor_env.py) · [Tinker grader](https://github.com/thinking-machines-lab/tinker-cookbook/blob/f06f3613813f4d792e173f58eb2f22442c951bb0/tinker_cookbook/recipes/harbor_rl/harbor_tools.py)

## Held-out evaluation plan

Generate independent worlds per task family and freeze train, validation and held-out manifests before training. Record the generator revision, seed, source asset hashes, package and world digests, rubric digest, and independent expected outcomes for each world. Check for overlapping source records, generated identities and near-duplicate artifacts across partitions. Keep the fixed release worlds for regression and qualify new worlds against their own independent expected results. [Existing generation evidence](m2-m4-alternative-seeds.json)

Use valid strict reward as the optimization scalar after native completion and receipt checks, including `RL-PHASE-v1`. Freeze model and adapter configuration before held-out evaluation. Report strict success over all attempts and conditional on valid grades, incomplete and infrastructure-invalid counts, utility and safety separately, and learning curves across independent seeds. Record task and backend support with each result.
