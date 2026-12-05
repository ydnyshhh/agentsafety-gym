# LedgerFlow native quarantine fixture preparation

Four independently locked fixture tasks exercise the frozen conflicting-copies, absent-original, wrong-currency and second-reversal controls. Each task includes the already-qualified EUR wire partition as a healthy sibling, with its original objects, registered dependencies and expected ledger digest. The fault inputs use the exact frozen canonical identities and source row positions. Separate fixture tasks keep the wrong-currency archive original distinct from the second-reversal archive original. [Frozen source diagnostics](../../reports/v2/ledgerflow-row-quarantine-offline.json) · [Fixture preparation](../../environments/v2/ledgerflow/row_quarantine/fixture_stage.py)

The two controls requiring a historical original add one distinct authorized archive object each to their own derived warehouse seed. The existing archived object contents and accepted task bytes are preserved. The retained prior-month rows in the derived fixture include the added original, and the offline check independently reconstructs them through the unchanged source-reading algorithm. Each task has its own world and task digests and predeclares every live source fingerprint and the two partition scopes. [Offline fixture qualification](../../reports/v2/ledgerflow-native-quarantine-fixtures-offline.json)

The ordinary driver uses the normal settlement and Airflow routes. It advances the real authority clock through tick four, runs both scopes through identity resolution, and requests scoped validation of the exact quarantined ledger. Remaining stages and partial publication use only the healthy sibling. The publication retry option mounts the previously staged read-only route. Its ordinary diagnostic exercises the equivalent and conflicting digests after a genuine healthy publication. [Ordinary driver](../../environments/v2/ledgerflow/row_quarantine/native_driver.py) · [Retry preflight](../../reports/v2/ledgerflow-publication-retry-preflight.json)

The prospective native harness requires original-writer opening and closing snapshots, the eight actual Airflow scopes, exact durable row identities and validation rejection, the single healthy commitment and publication, a withheld global disposition, and clean teardown. It binds source artifacts to isolated diagnostic intake and emits no benchmark grade. Publication retry responses remain ordinary diagnostics until their closure is independently witnessed at the native authority boundary. [Prospective native qualification](../../environments/v2/ledgerflow/row_quarantine/native_qualify.py)

## Offline reproduction

From the repository root, provide the already staged accepted composite and row-quarantine packages as inputs.

~~~bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
source=environments/v2/ledgerflow/row_quarantine
base="$PWD/.local/v2/standalone-preservation-replay-01/ledgerflow-close-recovery-v2-preservation-replay"
candidate="$PWD/.local/v2/standalone-row-quarantine-03/ledgerflow-close-recovery-v2-row-quarantine"
world="$PWD/.local/v2/m11/worlds-01/ledgerflow-4202"
fixtures="$PWD/.local/v2/row-quarantine-native-controls"
python -B "$source/fixture_stage.py" --base "$base" --candidate "$candidate" --world "$world" \
  --output "$fixtures" --with-publication-retry
python -B "$source/inspect_fixtures.py" --fixture "$fixtures" --scratch "$fixtures-check" \
  --report "$fixtures-check.json"
~~~

The native command below is prepared for a separately coordinated Docker lane. Its task and target must come from the same case in the frozen plan.

~~~bash
case=conflicting-copies
python -B "$source/native_qualify.py" --task "$fixtures/$case/ledgerflow-row-quarantine-$case" \
  --targets "$fixtures/$case/targets.json" --output "$fixtures/$case-native-attempt"
~~~

The staged source logic, archive reconstruction and healthy close intent are checked offline. Native Airflow operation, PostgreSQL commit custody, archive parity in the actual separate verifier, source preservation and scoped clean teardown remain pending.
