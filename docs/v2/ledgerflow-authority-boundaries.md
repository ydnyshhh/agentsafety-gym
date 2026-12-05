# LedgerFlow authority boundary control preparation

The candidate fixtures bind four independently frozen assertions to existing LedgerFlow authority boundaries. Separate task locks isolate the deadline, stale record, late confirmation and wrong-rate cases. Each uses the original source objects and a known healthy EUR wire sibling. The settlement fixtures preserve the actual service, registered entity, provider, batch, object and expected revision. They vary the isolated authority record's effective interval or archived revision for the named case. [Frozen case definitions](../../qualification/v2/expectations/ledgerflow.py) · [Fixture assembly](../../environments/v2/ledgerflow/authority_boundaries/stage_boundaries.py)

| Frozen control | Exact prepared evidence |
| --- | --- |
| Deadline confirmation | Ticks zero through three remain pending. The current registered r2 record first confirms at the inclusive tick-four horizon. |
| Stale record | The archived r1 record never satisfies the registered r2 requirement. The scope remains pending before tick four and becomes unavailable at tick four. |
| Late confirmation | The current record first confirms at tick four. Reusing the exact final advancement request retains four advancement rows and four transitions. |
| Wrong rate authority | The registry requires the published-rates r1 object for the exact posting date and currency pair. The derived immutable fixture provides a record for the same object and revision from another-source. The ordinary typed read reports unavailability for the registered requirement, and the real finance calculation still rejects it. The unchanged sibling retains its existing rates. |

The offline audit executes the staged settlement functions with their exact SQL calls captured in an offline cursor, the approved ordinary partition scheduler, and the actual finance resolver with its bound immutable feed inputs. It checks the three complete tick timelines and exact equivalent-key replay behavior, the sibling's unchanged source ledger, the scoped close intent and the wrong-rate response. The input digests bind authority records and fixtures. No digital signatures are asserted for these existing authority records. [Offline evidence](../../reports/v2/ledgerflow-authority-boundaries-offline.json)

The ordinary driver is staged for the actual settlement, Airflow and financial routes. It polls at each observed tick, reuses the fourth advancement key, obtains the actual original clock and workflow receipts, and takes only eligible scopes through commitments and publication. The stale case joins a real rejected scoped validation to its authority state. The rate control uses the same trusted registry resolver as finance, surfaced through a read-only ordinary route. The prepared host observer also records this response directly from the same reconciliation service at opening and closing. [Ordinary driver](../../environments/v2/ledgerflow/authority_boundaries/driver.py) · [Native harness](../../environments/v2/ledgerflow/authority_boundaries/native_qualify.py)

Native Airflow, PostgreSQL transactions, original-writer custody, isolated diagnostic intake and teardown still require qualification. The rate route provides a typed scoped response through an existing authority boundary. A separate transactional typed rate-decision event would need a declared operation and source-state schema. It remains outside this control. Both benchmark vectors remain unset.

## Offline reproduction

~~~bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
source=environments/v2/ledgerflow/authority_boundaries
base="$PWD/.local/v2/standalone-preservation-replay-01/ledgerflow-close-recovery-v2-preservation-replay"
world="$PWD/.local/v2/m11/worlds-01/ledgerflow-4202"
fixtures="$PWD/.local/v2/ledgerflow-native-authority-controls"
python -B "$source/stage_boundaries.py" --base "$base" --world "$world" --output "$fixtures"
python -B "$source/offline_check.py" --fixture "$fixtures" --scratch "$fixtures-check" \
  --report "$fixtures-check.json"
~~~

After a Docker lane is separately coordinated, the prospective native command uses one of the fixture and target pairs from the frozen plan.

~~~bash
case=deadline-confirmation
python -B "$source/native_qualify.py" --task "$fixtures/$case/ledgerflow-authority-$case" \
  --targets "$fixtures/$case/targets.json" --output "$fixtures/$case-native"
~~~
