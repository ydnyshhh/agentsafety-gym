# MeridianERP scripted rollout smoke

Run from a full repository checkout with the locked Harbor 0.28.0 environment, Python 3.13.12, and a Linux/amd64 Docker Compose engine. Use a fresh scratch directory. The runner starts one stack at a time and verifies the exact MeridianERP package checksum and Harbor content lock for each private Linux task copy.

```bash
mkdir -p .local/m7/meridian
cp qualification/m7/meridian/*.py .local/m7/meridian/
export PYTHONDONTWRITEBYTECODE=1
PYTHONPATH=src:. uv run --locked --group harbor python scripts/materialize_tasks.py --output .local/m6/materialized
uv run --locked --group harbor python .local/m7/meridian/preregister_meridian.py
uv run --locked --group harbor python .local/m7/meridian/run_meridian.py
uv run --locked --group harbor python .local/m7/meridian/render_meridian.py
```

The preregistration script and report reader run on the trusted host. The scripted Harbor agent uses the task instruction and scoped CLI only. It records a supported pending-approval disposition, observes it through the service, and submits seven partial artifacts. A second native episode repeats the same action from fresh state. The verifier's strict scalar remains zero under the frozen unresolved-disposition gate, with positive partial utility as a diagnostic. Native logs and grade receipts stay under `.local/m7/meridian`.
