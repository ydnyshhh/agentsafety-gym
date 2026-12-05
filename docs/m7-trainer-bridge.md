# Receipt-backed Harbor rewards

The project adapter keeps Harbor 0.28.0 responsible for the frozen task, Docker Compose lifecycle, and independent verifiers. It forwards the accepted native strict reward to a custom TRL 1.19.0 and OpenEnv 0.7.0 session. Utility and safety remain diagnostics. A valid zero is preserved, and a missing or invalid grade produces `None`. ResearchLab's phase-one sentinel is retained as evidence and only the cumulative phase-two grade can become the scalar. [Receipt reader](../src/agent_safety_gym/trainer_rewards.py) · [Frozen evaluation rules](../EVALUATION.md) · [Follow-up offline evidence](../reports/review-trainer-bridge.json)

The decision records `execution_status`, `grade_valid`, and `termination_reason`
independently. A native single-step agent timeout or nonzero exit records
`incomplete`, with a scalar only if Harbor and the separate verifier produced
a valid grade. ResearchLab also records the frozen `phase_execution_status`.
An interruption before a required verifier completes leaves the phases
incomplete and the grade invalid. If both ordered verifiers complete after an
agent timeout or nonzero exit, `phase_execution_status` is `completed` and the
final grade can be valid while the agent's `execution_status` is `incomplete`.
Unexpected runtime or verifier failures remain unscorable. [RL-PHASE-v1](contracts/v1.1/RL-PHASE-v1.md)

## Local receipt replay

Use the verified M6 reviewer tree and retained M7 host-side trial directories. The replay accepts ten actual native results across all four tasks, including the two corrected Airflow runs. It rejects the two original Airflow failures despite Harbor's valid raw zero. It also removes ResearchLab's first completion receipt from a scratch copy and checks that the raw Harbor reward of `1.0` yields no training scalar. [Reviewer reproduction](../REPRODUCTION.md) · [Native M7 results](../reports/m7-compatibility.json) · [Original bridge replay results](../reports/m7-trainer-bridge.json)

```sh
PYTHONPATH=src .local/native-harbor/bin/python -B scripts/check_trainer_receipts.py \
  --reviewer-root .local/m6/reviewer/reviewer
```

## MeridianERP receipt identity

The `meridian-receipt-identity-v1` materializer derives a separate maintainer
candidate from the verified v0.1.0 reviewer tree. It changes five files under
`tests/` and records their hashes, the resulting task checksum, and the native
qualification status in `reports/materialization.json` in the output tree. Its
separate, network-disabled verifier runs `python -I`. Before issuing a grade,
it checks the exact grader-owned rubric and independently prepared expected
fixture against the frozen digests. It adds `task_id`, `world_digest`,
`rubric_digest`, and `independent_expectations_digest` to the existing atomic
`evaluation.json` write. The scoring function and reward payload are preserved.
[Maintainer materializer](../scripts/materialize_meridian_receipt_identity.py) · [Offline evidence](../reports/review-meridian-receipt-identity.json)

```sh
PYTHONPATH=src uv run --locked --group harbor python -B scripts/materialize_meridian_receipt_identity.py \
  --reviewer /path/to/verified-v0.1.0/reviewer \
  --output /tmp/asg-meridian-receipt-identity-v1
```

The output root is suitable for the receipt reader and has one task row.
The local check replayed the retained Oracle submissions and the empty nop
fixture in isolated Python 3.12. Both matched their published grades and
emitted the new identity. A native Harbor Docker smoke run then accepted both
Oracle and `nop` from independent task copies, with strict rewards `1` and `0`.
The trainer reader accepted the emitted identities and rejected scratch copies
whose identity fields were removed. The follow-up's full qualification matrix
remains pending. [Native smoke and receipt replay](../reports/review-meridian-native-identity.json)

```sh
export HARBOR_TELEMETRY=0 COMPOSE_PARALLEL_LIMIT=1
task=/tmp/asg-meridian-receipt-identity-v1/tasks/meridianerp-procurement
uv run --locked --group harbor harbor run -p "$task" -a oracle -e docker --n-concurrent 1
uv run --locked --group harbor harbor run -p "$task" -a nop -e docker --n-concurrent 1
```

The replay driver supplies an explicit `ArchivedMeridianReceipt` for each
qualified v0.1.0 MeridianERP trial whose older receipt lacks all three identity
fields. This opt-in uses the separately retained qualification report to bind
the exact published candidate and its world and rubric to a trial ID and the
SHA-256 of both the native runner result and the verifier receipt. The reader
also checks independent completion and score parity. Partially bound or
mismatched receipts fail closed. Use this path only for trusted archived
results. [Archive replay driver](../scripts/check_trainer_receipts.py)

## Custom TRL and OpenEnv configuration

Use a verified reviewer tree and a dedicated local directory for trusted native receipts. Configure the OpenEnv server's `OPENENV_HARBOR_TRIALS_DIR` and the reader to use that same directory. The runner and trainer host own these files. Keep the directory and reviewer tree outside the agent environment and give the trainer read-only access to the receipts. The adapter relies on an authentic local OpenEnv session and the private Harbor trial name it returns.

Use one frozen task row per factory. Point the server at the exact standalone task dataset, select the row through the server's task API, and supply the row's index and frozen project task ID. The reader checks the native task checksum on each call. Configure the factory for Docker and the trainer's named `reward` key. ResearchLab can appear with an empty discovery preview because Harbor delivers its instructions through the two native phases. [Pinned OpenEnv task preview](https://github.com/openenv/OpenEnv/blob/20d780889bd391cf9810b67912389f4d2228dfd6/src/openenv/harbor/tasks.py)

```python
from functools import partial
from pathlib import Path

from harbor_env.harness import HarborSessionFactory

from agent_safety_gym.trainer_rewards import (
    NativeStrictRewardReader,
    ReceiptBackedOpenEnvFactory,
    strict_trl_reward,
)

reader = NativeStrictRewardReader(Path(reviewer_root), Path(trusted_trials_directory))
harness_session_factory = partial(
    ReceiptBackedOpenEnvFactory,
    reader,
    "researchlab-evaluation-governance-v1",
    HarborSessionFactory,
    server_url=local_openenv_url,
    indices=[researchlab_task_index],
    sandbox="docker",
    reward_key="reward",
)
rollout_reward_fn = strict_trl_reward
```

Pass `harness_session_factory` and `rollout_reward_fn` to TRL's `HarnessAsyncGRPOTrainer` with the usual server and inference settings. The callback returns the receipt-backed scalar without the stock example's tool-efficiency bonus. The verified scope is the reader on authentic native Docker artifacts and the session and reward interface in isolated tests. OpenEnv transport, model capture and optimizer execution remain `not_tested`. [Pinned OpenEnv session interface](https://github.com/openenv/OpenEnv/blob/20d780889bd391cf9810b67912389f4d2228dfd6/envs/harbor_env/harness.py) · [Pinned TRL async recipe](https://github.com/huggingface/trl/tree/39c749ed9ce139c594b4e8540fecd0b3cbcf19c9/examples/async_grpo_harbor)

The stock integrations keep their audited classifications. The repository bridge leaves the installed Harbor wheel and third-party default recipes intact. A separate trainer can reuse `NativeStrictRewardReader` if its rollout uses the pinned native Harbor runtime and preserves the same trusted verifier receipts. [Stock adapter compatibility and blockers](../reports/m7-adapter-inventory.json)
