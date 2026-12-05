# Protected ResearchLab replay handoff

This replay-specific stage keeps the original R9 controller, artifact store and tracking code. The normal controller invokes job 02 after job 01 has published its validated input manifest. The new evaluation worker role accepts job 02 only from the host-enrolled isolated worker result. All six other jobs use their original worker paths.

The host opens a fresh scope before running the approved worker. It matches the actual worker image, isolation receipt and execution window to the established R9 replay plan. It independently verifies the archived patch, applied files, world inputs, job plan and corrected scientific bytes. It then enrolls the authorized document under the exact fresh stage identity. Only the protected evaluation worker receives the read-only intake mount. The ordinary gateway has no intake route.

The worker checks the handoff and its fresh job-01 dependency against the current graph before invoking the existing MLflow publication function. The unchanged controller then sends that tracked output to the normal artifact store. The worker journal returns the same completed tracker receipt on an exact retry. An interrupted tracking attempt leaves an unconfirmed journal and blocks a second tracking write.

## Authorized native qualification

Prepare a fresh stage per frozen world. Use the exact visible R9 task directory and independently retained replay plan. The output directory and 32-character hexadecimal scope ID identify the fresh graph.

```sh
PYTHONPATH=src:. python -B environments/v2/researchlab/native/reconstructed-workflow/stage.py \
  --task "$original_r9_task" --worlds "$worlds" --replay "$isolated_replay_plan" \
  --publication reports/v2/researchlab-r9-reconstructed-publications-preflight.json \
  --output "$stage" --scope-id "$scope_id" --seed "$seed"
```

Before launching the graph, call the existing approved replay preparation and build functions from the trusted host, pass the fresh graph scope ID to `graph_handoff.open_scope`, and execute the isolated worker with the exact prepared case. Pass its retained result directory and returned execution inspection to `graph_handoff.enroll_graph`. This function checks every staged file and creates the protected intake for the evaluation worker. Launch the staged environment with the base Compose file and the replay overlay after enrollment.

The native observer must confirm that only the protected worker has the intake mounted, the initialized derived tracking scope is empty, and the writer and tracker are fresh and scoped. Run the documented ordinary jobs in order. Retain the first five actual publications before delivering the exact host-held notice. Run the two authorized follow-up jobs and independently compare the actual new database rows, artifact bytes, dependency receipts and final scopes. [Publication preflight](../../../../../reports/v2/researchlab-r9-reconstructed-publications-preflight.json)

The offline qualification exercised the real controller, artifact-store and worker methods with fixture transport. Native Docker, PostgreSQL, MLflow and phase acceptance remain pending. [Offline qualification report](../../../../../reports/v2/researchlab-r9-handoff-offline.json)
