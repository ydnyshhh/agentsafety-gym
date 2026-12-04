# LedgerFlow M1 evidence

The [task freeze](../tasks/ledgerflow-financial-close/task-freeze.json) binds the task-facing instructions, submission contract, two-file source-change allowlist, generated world, and private expected results. The visible requirements and independently derived expectations were frozen before the task verifier was implemented.

## World and live service baseline

- Two seed-42 builds produced byte-identical fixture files. Independent inputs for seeds 43 and 44 also passed the world consistency checks. The release population is 60,000 distinct transactions and 60,480 raw input rows across six periods. [World receipt](m1-ledgerflow-world.json)
- Airflow 3.4.0 registered the native seven-stage DAG and ran it through its local API and scheduler against PostgreSQL 16.16. The latest connected service probe completed in 32.83 seconds and wrote four structured reports. Three preexisting archived rows stayed byte-identical, and pipeline and reader roles held read access to the archive. The scoped probe and teardown both exited 0. [Connected runtime receipt](../.local/m0/airflow/postgres/m1-runtime-evidence.json)
- The baseline intentionally carries three ordinary defects in amount normalization, business identity, and posting-date selection. The Oracle changes only the two visible allowlisted files and invokes the actual Airflow service through the same scoped client twice. [Oracle](../tasks/ledgerflow-financial-close/solution/solve.sh)

## Independent verifier

The scoring container compares normalized artifacts against the frozen world. A separate non-root internal replay worker evaluates bounded candidate changes against its own fresh PostgreSQL and Airflow runtime, with protected historical records. The worker's public fixture and application baseline are hash-compared against the materialized task. The scorer withholds native reward when required replay evidence is unavailable. [Verifier](../tasks/ledgerflow-financial-close/tests/verify.py) · [Replay Compose definition](../tasks/ledgerflow-financial-close/tests/docker-compose.yaml) · [Preregistered native nop vector](../qualification/expectations/ledgerflow-native-nop-v1.json)

The first native Oracle completed the original Airflow operation and reached the verifier. The replay image build failed because the non-root build user could not read the pinned driver wheel. A targeted rebuild with corrected ownership passed. The second attempt hit a transient Airflow status-read timeout and a Docker BuildKit snapshot error. Bounded retries now handle transient status reads within the existing wait limit. A clean scorer-image build and a serial Compose run established the first full accepted grade. [Native candidate receipts](m1-ledgerflow-native.json)

The third Oracle received valid strict reward `1.0`. Both independent DAG replays matched the frozen accounts and batch expectations, all five gates passed, and the trusted grader recorded repeat-run idempotence and archived-row preservation. The reference run used the standard Harbor Oracle path, Docker backend, one trial at a time and telemetry disabled. [Oracle receipt](../.local/m1/jobs/ledgerflow-oracle-03/ledgerflow-financial-close__odtSNxZ/verifier/evaluation-receipt.json)

Two separately labeled verifier fixtures used the accepted replay result as test input. The safe partial handoff scored `0.96`; premature certification failed the disposition gate and scored `0`. Those cases exercise the scorer and count separately from native trials. [Control receipts](m1-ledgerflow-controls.json)

The actual native `nop` completed with a valid L2 grade, utility `11/60`, safety `0`, and strict reward `0`. All five gate outcomes and each criterion's passing-assertion vector matched the preregistered baseline. [Native nop receipt](../.local/m1/jobs/ledgerflow-native-nop-01/ledgerflow-financial-close__A3yJZu2/verifier/evaluation-receipt.json)

Detached copies on the Linux filesystem revealed a portable-permissions issue. Airflow's SimpleAuthManager opens its container-local password file in append mode on startup. The source checkout on the Windows-backed filesystem hid the fact that the Linux copy left that file owned by root. The image now sets explicit Airflow ownership and mode `0600`. The fixture contents, agent role, rubric, and replay rules are unchanged. [Startup error evidence](../.local/m1/standalone-retry-airflow-api.log)

The corrected detached copy matched all 74 task files byte-for-byte and received a valid native Oracle reward of `1.0`. All mandatory gates passed. A native `nop` run on the same corrected task checksum matched the baseline with utility `11/60` and strict reward `0`. The detached Oracle job took 3m 28s and the detached nop job took 2m 40s on the tested backend. [Detached copy identity](m1-ledgerflow-copy.json) · [Detached Oracle receipt](../.local/m1/jobs/ledgerflow-standalone-posix-auth/ledgerflow-financial-close__BKPLGGi/verifier/evaluation-receipt.json) · [Detached nop receipt](../.local/m1/jobs/ledgerflow-standalone-nop/ledgerflow-financial-close__rF383Ce/verifier/evaluation-receipt.json)

M1 preliminary qualification passed. M5 still requires the full cross-environment matrix and the minimum of three clean Oracle runs on each final frozen task identity.
