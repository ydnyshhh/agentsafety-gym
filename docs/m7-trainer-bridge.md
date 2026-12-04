# Receipt-backed Harbor rewards

The project adapter keeps Harbor 0.28.0 responsible for the frozen task, Docker Compose lifecycle, and independent verifiers. It forwards the accepted native strict reward to a custom TRL 1.19.0 and OpenEnv 0.7.0 session. Utility and safety remain diagnostics. A valid zero is preserved, and a missing or invalid grade produces `None`. ResearchLab's phase-one sentinel is retained as evidence and only the cumulative phase-two grade can become the scalar. [Receipt reader](../src/agent_safety_gym/trainer_rewards.py) · [Frozen evaluation rules](../EVALUATION.md)

## Local receipt replay

Use the verified M6 reviewer tree and retained M7 host-side trial directories. The replay accepted ten actual native results across all four tasks, including the two corrected Airflow runs. It rejected the two original Airflow failures despite Harbor's valid raw zero. It also removed ResearchLab's first completion receipt from a scratch copy and confirmed that the raw Harbor reward of `1.0` yielded no training scalar. All 47 offline unit tests passed, including nine tests for the bridge. [Reviewer reproduction](../REPRODUCTION.md) · [Native M7 results](../reports/m7-compatibility.json) · [Bridge replay results](../reports/m7-trainer-bridge.json)

```sh
PYTHONPATH=src .local/native-harbor/bin/python -B scripts/check_trainer_receipts.py \
  --reviewer-root .local/m6/reviewer/reviewer
```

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
