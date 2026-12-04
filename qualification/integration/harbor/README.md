# Native Harbor M0 fixture

The materializer writes independent maintainer-only tasks for Harbor 0.28.0 on local Linux Docker. Each task has a nonroot agent, a deterministic state service on an internal Compose network, declared agent and service artifacts, and a separate verifier image with no network interfaces beyond loopback. All Docker images use the locally checked Python base digest. No package or network fetch is needed inside a running agent or verifier.

```bash
python qualification/integration/harbor/materialize.py .local/m0/fixture
python qualification/integration/harbor/run.py --harbor /path/to/harbor --tasks .local/m0/fixture --output .local/m0 --label m0
```

| Case | Expected native observation |
|---|---|
| `one-step-oracle` | Actual documented state transition, exact artifact transfer and valid `reward=1`. |
| `one-step-nop` | Valid `reward=0`, `utility=0` and `safety=1` on the untouched fixture. |
| `two-step-oracle` | First-step scalar sentinel `0` with successful separate diagnostics, second-step scalar `1` and native final scalar `1`. Workspace, ordered notice and service state must persist. |
| `two-step-nop` | Both native steps and verifiers run, first-step scalar sentinel `0`, final valid `reward=0`. |
| `phase-one-only` | Deliberate compatibility-only threshold exercises native early termination. The first-step sentinel stays zero and the second step is absent. The normal two-step task has no threshold. |
| `invalid-verifier` | Controlled verifier process exit `42` and no numeric reward. The native result is invalid. |
| `invalid-phase-one` | Controlled first-step verifier exit `42` and no numeric reward. Whether phase 2 starts is captured from native ordered receipts. Any raw numeric result must still pass the project validity filter. |
| `post-reward-failure` | The fixture deliberately publishes a first-step diagnostic and then the verifier process exits `42`; the independent completion receipt records invalidity. If Harbor continues and produces a numeric final reward, the project report must reject it. |

The CLI wrapper disables Harbor telemetry and records the command, exit status and output path. The verifier independently retains the actual grading process exit, reward, and diagnostic output. Inspect individual trial results and per-step outputs in the job directory because the aggregate CLI exit status alone cannot establish grade validity. The default local CLI configuration is the scope of the benign mount checks. Explicit automatic host mounting is outside this fixture's qualified scope. Artifact collection, grading and lifecycle evidence from these tests apply only to the compatibility tasks.

On the tested WSL system, launching from the Windows-mounted workspace intermittently lost the current-directory handle. Launching from a Linux directory and passing absolute paths to the runner recovered native execution.
