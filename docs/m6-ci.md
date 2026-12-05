# Release qualification workflows

The two owner-managed workflows require an explicit dispatch from the repository owner on the default branch with `authorize_owner_runner` enabled. They use separate labels for Linux x86-64 runners, share a concurrency group, and retain logs and receipts on the host under the run-specific checkout. GitHub receives step outcomes. These workflows have read-only repository access and use a fixed checkout action revision with runner v2.327.1 or newer. [GitHub workflow dispatch](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch), [actions/checkout v5.0.0](https://github.com/actions/checkout/releases/tag/v5.0.0).

## GitHub-hosted source verification

`hosted-release-validation.yml` uses GitHub's standard Ubuntu 24.04 x64 runner. It installs pinned verification tools, checks the locked project, and rebuilds the exact published v0.1.0 reviewer archive for independent checksum and task identity verification. It also verifies the portable native receipts and regenerates the cold-run timing summary. It can run on affected pull requests, pushes to `main`, or manual dispatch. Native Docker qualification remains in the owner-managed workflow and the published cold-run evidence. [Hosted workflow](../.github/workflows/hosted-release-validation.yml) · [GitHub runner reference](https://docs.github.com/en/actions/how-tos/write-workflows/choose-where-workflows-run/choose-the-runner-for-a-job) · [Locked uv setup](https://docs.astral.sh/uv/guides/integration/github/)

The review's read-only GitHub check found no Actions runs and no registered self-hosted runners. The owner-only dispatch request was rejected by the automatic approval reviewer, which required explicit authorization for jobs on an external owner runner. The hosted workflow is available in the current workspace changes. Its source checks and package rebuild passed a local Linux rehearsal. [CI status and verification scope](../reports/review-ci-status.json)

## Source and reviewer archive

`release-validation.yml` uses the `agentsafety-gym-validation` runner label. The runner needs Git, Bash, uv 0.11.4, Python 3.13.12, Ruff 0.11.13, and ty 1.1.0. Prepare the project's locked `harbor` dependency group in the runner's uv cache before dispatch. The job resolves the committed lock offline and uses the frozen baseline Git tree to materialize tasks. [uv 0.11.4](https://github.com/astral-sh/uv/tree/0.11.4), [uv environment settings](https://docs.astral.sh/uv/reference/environment/), [Ruff 0.11.13](https://github.com/astral-sh/ruff/releases/tag/0.11.13), [ty 1.1.0](https://github.com/astral-sh/ty/releases/tag/1.1.0).

The workflow runs Ruff's correctness rules over first-party source and scripts, type-checks the `agent_safety_gym` package, validates the frozen contracts and schemas, and runs the standard library test suite. It independently materializes all four tasks, builds the reviewer archive, and checks its integrity, dependency and image locks, and retained M5 native qualification evidence. The archive and command logs are stored under `.local/m6/ci-validation` inside the run checkout.

Run the same release scripts from a Linux checkout with full Git history. Use a fresh output directory for each build.

```bash
export PYTHONPATH="$PWD/src:$PWD"
uv sync --locked --group harbor --python 3.13.12
ruff check --no-cache --select E9,F63,F7,F82 src scripts qualification tests .github/workflows
ty check --python .venv/bin/python src/agent_safety_gym
uv run --locked --group harbor python scripts/validate_contracts.py
uv run --locked --group harbor python -m unittest discover -s tests -v
uv run --locked --group harbor python scripts/materialize_tasks.py --output .local/m6/materialized
uv run --locked --group harbor python scripts/package_release.py --output .local/m6/reviewer
uv run --locked --group harbor python scripts/check_release.py --package .local/m6/reviewer
```

## Native standalone copies

`native-harbor.yml` uses the `agentsafety-gym-native` runner label and the same pinned Python and uv versions. The runner also needs access to a dedicated Linux/amd64 Docker engine and Compose plugin. Prepare the uv cache and the pinned image and dependency inputs for the chosen build mode. `warm` permits Harbor's available images and `rebuild` requests Harbor's `--force-build`. A cold-build claim requires an independently clean engine or build cache and its own evidence. [Harbor 0.28.0 source revision](https://github.com/harbor-framework/harbor/tree/5e117052dfa4a6262c93fc5d5655473b0ce38969).

The job materializes the frozen task trees, creates a fresh independent Linux filesystem copy for each of 16 serial native trials, and binds results to the task checksum and Harbor lock. Each task requires three identical full-credit Oracle outcomes and its exact preregistered nop outcome. ResearchLab also requires trusted ordered phase receipts. The runner samples CPU and memory and checks for leftover trial-scoped containers, volumes, and networks. Job records, grades, resource samples, and the aggregate receipt stay under `.local/m6/ci-native` inside the run checkout. The retained M5 qualification casebook separately covers alternate agents, outages, and other controls.

```bash
export PYTHONPATH="$PWD/src:$PWD:$PWD/scripts"
export HARBOR_TELEMETRY=0 COMPOSE_PARALLEL_LIMIT=1
mkdir -p .local/m6/native/logs
uv run --locked --group harbor python scripts/materialize_tasks.py --output .local/m6/native/materialized
uv run --locked --group harbor python .github/workflows/native_harbor.py --output .local/m6/native --build-mode warm
```
