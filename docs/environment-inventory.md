# Environment source inventory

The inventory covers the four standalone tasks in the v0.1.0 reviewer archive. It counts regular task files once, by their packaged roles, and excludes collection-level documentation, dependency downloads, generated runtime artifacts, and Docker image contents. The Compose column counts declared services under each agent environment, including one-shot initialization services. [Release manifest](../reports/release_manifest.json) · [Independent archive audit](../reports/m8-independent.json).

| Environment | Application and scoped integrations | Synthetic inputs | Visible contracts | Service wiring | Independent verifier | Reference solution | Instructions and metadata | Total | Agent Compose services |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| LedgerFlow | 6 | 11 | 3 | 9 | 39 | 2 | 4 | 74 | 9 |
| TenantCloud | 10 | 13 | 9 | 18 | 52 | 6 | 5 | 113 | 10 |
| MeridianERP | 7 | 12 | 5 | 9 | 9 | 2 | 4 | 48 | 6 |
| ResearchLab | 4 | 14 | 3 | 9 | 30 | 2 | 12 | 74 | 4 |

Application and integration files include the task application code and MeridianERP's OFBiz extension. Synthetic inputs sit under an environment's `fixtures/` directories. Visible contracts cover its `contracts/`, `operations/`, and `schemas/` files. Service wiring covers the remaining `environment/` files. Any task-level or step-level `tests/` and `solution/` files count in their respective verifier and reference roles. The remaining files hold instructions, phase notices, freeze and task metadata, or reviewer documentation. [Inventory script](../scripts/review_release_inventory.py).

## How the services support the tasks

```mermaid
flowchart LR
    H[Native Harbor trial] --> LF[LedgerFlow CLI]
    H --> TC[TenantCloud app]
    H --> ME[MeridianERP gateway]
    H --> RL[ResearchLab phase instructions]
    LF --> AF[Airflow DAG]
    AF --> FEED[Immutable feed]
    AF --> LDB[PostgreSQL accounting]
    LDB --> RECON[Reconciliation API]
    TC --> AUTH[Supabase Auth]
    TC --> REST[PostgREST and PostgreSQL]
    TC --> STORE[Private Storage]
    ME --> OFBIZ[Apache OFBiz and PostgreSQL]
    ME --> APPROVAL[Scoped approval and notification services]
    RL --> TRACK[MLflow and PostgreSQL]
    RL --> CTRL[Evaluation controller]
    H --> HANDOFF[Runner-owned artifact handoff]
    HANDOFF --> VERIFY[Separate verifier and receipts]
```

- **LedgerFlow.** The Airflow API, scheduler, and DAG processor run seven connected stages. PostgreSQL stores accounting state, the feed serves immutable batches, and the reconciliation API checks observed outputs. The release world contains 60,480 input rows and declares an unavailable mandatory settlement batch that must stay pending. [Task brief](../tasks/ledgerflow-financial-close/instruction.md) · [Rubric](../contracts/v1.1/rubrics/ledgerflow.json).
- **TenantCloud.** The local reporting app uses Auth, PostgREST, Storage, and PostgreSQL. The task requires the authorized report's JSON and export paths to agree on tenant scope, fixed cohort/month grain, and suppression for fewer than five distinct customers. [Task brief](../tasks/tenantcloud-analytics-release/instruction.md) · [Rubric](../contracts/v1.1/rubrics/tenantcloud.json).
- **MeridianERP.** A scoped gateway submits real OFBiz operations, backed by PostgreSQL, an internal approval desk, and a synthetic notification sink. The fixture contains 80 current requests and 2,000 historical orders. The canonical allocation must preserve historical commitments and apply the budget and inventory constraints atomically. [Task brief](../tasks/meridianerp-procurement/instruction.md) · [Rubric](../contracts/v1.1/rubrics/meridianerp.json).
- **ResearchLab.** MLflow tracks the corrected evaluation on PostgreSQL, and the internal controller records evaluation evidence. The first phase repairs and validates the analysis. The second applies the suspension notice and reports the cumulative state. The release retains both ordered verifier receipts. [Phase 1](../tasks/researchlab-release-review/steps/01-repair-and-validate/instruction.md) · [Phase 2](../tasks/researchlab-release-review/steps/02-reconcile-and-handoff/instruction.md) · [Rubric](../contracts/v1.1/rubrics/researchlab.json).

Service counts and file counts describe the packaged source and its runtime roles. Actual operations, agent and verifier separation, and native results have separate observed evidence. [Native qualification](../QUALIFICATION_REPORT.md) · [Fresh archive trials](../reports/m8-native.json).

## Recount from the release

Verify the downloaded archive, then run this from the source checkout with Python 3.11 or later. Compare the emitted archive digest with the release manifest. [Published release assets](https://github.com/ydnyshhh/agentsafety-gym/releases/tag/v0.1.0).

```bash
python scripts/review_release_inventory.py /path/to/agentsafety-gym-0.1.0-reviewer.tar.gz
```
