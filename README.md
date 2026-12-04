# AgentSafety-Gym

AgentSafety-Gym contains four synthetic, standalone Harbor environments. The v1.1 contracts define their tasks, independent scoring and qualification gates. See the [freeze decisions](contracts/freeze-decisions.md), [qualification registry](qualification/registry.json), and [milestone evidence](reports/milestones.json).

The [freeze manifest](contracts/v1.1/freeze.json) binds the specification, visible task inputs, rubrics and independent expectations. The [M2–M4 qualification report](reports/m2-m4-qualification.md) links native trials, deliberate controls, resource samples and unresolved limitations.

Run the offline checks on Linux with the locked Python dependencies.

```bash
PYTHONPATH=src:. uv run --locked python scripts/validate_contracts.py
PYTHONPATH=src:. uv run --locked python -m unittest discover -s tests -v
```
