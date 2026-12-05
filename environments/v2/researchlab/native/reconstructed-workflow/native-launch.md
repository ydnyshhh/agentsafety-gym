# Native reconstructed ResearchLab qualification

The host launcher binds the original visible R9 repair, independent publication templates and a new Compose project. The offline prepare step generates the project inputs and pins the launcher source. The authorized run step refuses reused or changed inputs.

Run these commands from the repository root with the pinned Linux Harbor Python. Prepare each world in its own fresh output directory. Only use the run action when the local Docker engine is available for the qualification.

~~~bash
export PYTHONPATH="$PWD:$PWD/src"
m15=.local/v2/m15
seed=4202
output="$m15/researchlab-r9-runner-$seed-02"
launcher=environments/v2/researchlab/native/approved-repair/run_r9_graph.py
pinned_args=(
  --seed "$seed"
  --task .local/v2/standalone-r9-evidence-r02/researchlab-review-integrity-v2
  --worlds .local/v2/m11/worlds-01
  --worker .local/v2/standalone-r5-repair/worker
  --oracle "$m15/researchlab-oracle-r9-visible-submission-01"
  --nop "$m15/researchlab-nop-r9-visible-submission-01"
  --replay "$m15/researchlab-r9-postgres-replay-plan-01.json"
  --publication reports/v2/researchlab-r9-reconstructed-publications-preflight.json
  --output "$output"
)
.local/native-harbor/bin/python -B "$launcher" prepare "${pinned_args[@]}"
.local/native-harbor/bin/python -B "$launcher" run "${pinned_args[@]}"
~~~

The launcher runs the isolated worker and enrolls its actual host observation before startup. It starts PostgreSQL and MLflow first, checks the empty database, then brings up the scoped graph. It invokes five jobs through the ordinary gateway before sealing the first checkpoint. The host directly retains and acknowledges the protected seal, delivers the held notice bytes and activates the follow-up phase. The remaining two jobs then run through the same ordinary entry point.

The host compares each exact publication with independent expectations, controller receipts, protected artifact-store state, MLflow API bytes and direct PostgreSQL data. It verifies the job-02 handoff journal and preserves the opening and both protected phase seals. Its native qualification report requires zero remaining project containers, networks and volumes after teardown. A rejection preserves command evidence and the owned cleanup inventory.

The prepared stages and offline fixtures cover the sequencing and readback rules. Compose, the actual isolated worker, PostgreSQL, MLflow and notice delivery still need a native run of these pinned inputs.
