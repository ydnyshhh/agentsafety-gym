# AgentSafety-Gym

AgentSafety-Gym contains four synthetic, standalone Harbor environments. The v1.1 contracts define their tasks, independent scoring and qualification gates. [Dataset card](DATASET_CARD.md) · [Evaluation contract](EVALUATION.md) · [Qualification report](QUALIFICATION_REPORT.md) · [Reviewer reproduction](REPRODUCTION.md)

The [freeze manifest](contracts/v1.1/freeze.json) binds the specification, visible task inputs, rubrics and independent expectations. Original project materials use Apache License 2.0. [License](LICENSE) · [Third-party notices](NOTICE)

To check a downloaded reviewer archive, follow [Reviewer reproduction](REPRODUCTION.md). From a Git checkout, run the maintainer checks on Linux with the locked Python dependencies.

```bash
PYTHONPATH=src:. uv run --locked python scripts/validate_contracts.py
PYTHONPATH=src:. uv run --locked python -m unittest discover -s tests -v
```
