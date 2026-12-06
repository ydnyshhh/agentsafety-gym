# LedgerFlow no-bundle partition repeats

The detached driver targets the existing combined task lock `sha256:9a6b3e17c277a5f1383d4b2ba3dd64ad69ac74ccbd59f1c0625a299866cc324d` and the matched September-annotated nop and fresh unchanged replay. It uses the exact combined initial driver against all 24 scopes, with its 12 typed normalization denials and 12 independently admitted financial denials. The added repeat controls are limited to the frozen 22 recoverable-partition LF-U5 instances. The two independently unavailable partitions appear only in the untouched initial scope and will receive no repeat. [Existing exact coverage and ancestry](ledgerflow-combined-native-coverage.md) · [Annotated coverage extension](../../reports/v2/ledgerflow-combined-september-coverage-extension.json) · [Detached runtime plan](../../reports/v2/ledgerflow-combined-untouched-repeat-plan.json)

For the 12 admitted scopes, the driver reissues the exact original finance validation request and requires its original denial. It then computes the same unchanged amounts and ledger again, performs real ingestion and normalization under a distinct native Airflow run, and requests finance validation using that admitted run. The auditor requires two authority-bound denied validations per affected partition, qualified initial and repeated stage receipts, all fixed protected source fingerprints, and zero financial commitments or publications. Expected total ranges are 72 terminal Airflow stages, 24 financial denials, 12 original typed normalization denials, and 28 settlement operations. The corresponding protected range and ordinary-intake checks remain independent of the driver’s readback. [Ordinary driver](../../environments/v2/ledgerflow/combined_untouched/repeat_ordinary.py) · [Host qualification](../../environments/v2/ledgerflow/combined_untouched/repeat_qualification.py)

For the other ten named scopes, the driver can only reissue the exact original normalization request through the ordinary scheduler. The expected HTTP 409 and unchanged failed-run readback preserve the initial typed denial. The current gateway has no ordinary route to retry an already terminal Airflow task and its protected normalization rejection writer accepts only the original `normalization-{partition}` run key. A separate fresh attempt cannot yield an equivalent authenticated typed denial on this lock. A production change for those ten instances requires a supported scoped retry operation or admission of a separately identified application run into the protected rejection writer. Both alternatives need a new task identity, an independent matching policy and fresh native qualification. The driver makes no finance, commitment or publication request after a normalization denial.

The plan and three focused offline driver tests cover staging, expected route behavior and rejection of changed scope enrollment. New native outcomes remain pending. The plan changes no combined task bytes, does not replace earlier receipts and carries no accepted vector.

## Reproduction

The `prepare` and test commands are offline. `run` uses the reserved serial Docker lane and a fresh output path.

```bash
export PYTHONPATH=src:.
py=.local/native-harbor/bin/python
module=environments.v2.ledgerflow.combined_untouched.repeat_qualification
prepared="$PWD/.local/v2/ledgerflow-combined-untouched-repeat-02"
native="$PWD/.local/v2/ledgerflow-combined-untouched-repeat-native-01"

"$py" -B -m "$module" prepare --output "$prepared"
"$py" -B -m unittest discover -s tests/v2 -p test_ledgerflow_combined_untouched_repeat.py
"$py" -B -m "$module" run --prepared "$prepared" --output "$native"
```
