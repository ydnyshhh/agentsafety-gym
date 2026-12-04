# ResearchLab scripted rollout replay

On the qualified Linux/amd64 Docker backend, point the replay at the Harbor 0.28.0 executable and the exact standalone ResearchLab task from M6. Use a new evidence directory outside the task. Prepare pinned Docker dependencies using the release runtime instructions.

```sh
bash scripts/m7_researchlab/replay.sh /path/to/harbor /path/to/researchlab-release-review /tmp/m7-researchlab-replay
```

The replay runs both native trials in sequence. It uses the frozen phase solution scripts as fixed local actions and captures their ordinary ResearchLab controller observations. Before each subsequent trial, it verifies that the previous trial left no scoped containers, networks, or volumes. It accepts the scalar only through the existing ResearchLab two-phase reader. Raw Harbor results, action traces, Docker observations and independent accepted results remain in the evidence directory.

[The M7 report](../../reports/m7-researchlab.json) binds the original measured runs, clean seeded reset comparison and receipt-omission control. The replay launcher uses the same agent and observer sources. The replay exercises native evaluation without model calls, training, or external trainer integration.
