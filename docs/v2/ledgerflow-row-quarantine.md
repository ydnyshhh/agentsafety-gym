# LedgerFlow source-row quarantine

The separate candidate stages row-level quarantine on the accepted composite task's existing source and reconciliation path. It keeps the frozen fixture dataset and the approved four-file replacement bundle. Healthy ledger and identity-stage payloads use the same shape and canonical digests. The candidate's support code and task lock have independent identities. [Accepted composite qualification](../../reports/v2/ledgerflow-preservation-replay-qualification.json) · [Candidate assembly](../../environments/v2/ledgerflow/row_quarantine/assemble.py)

The authoritative decoder continues to check the registered entity, source, account, provider, batch, object digest and source revision before row classification. The classifier retains each quarantined object's ID, one-based raw ordinal, canonical business identity and content digest. Identical canonical copies retain the original ordinal rule, and out-of-period rows retain their separate disposition. The identity-resolution outcome carries exact row reasons under the existing reconciliation stage receipt. The existing PostgreSQL stage transaction owns that receipt and returns it through the normal scoped receipts endpoint. [Classifier](../../environments/v2/ledgerflow/row_quarantine/classification.py) · [Frozen classification order](../../contracts/v2/ledgerflow/LF-CLOSE-v2.md)

| Frozen control | Row disposition |
| --- | --- |
| Conflicting copies | Every copy of the conflicting business identity is quarantined under its own source location. |
| Absent original | The reversal retains its original key and evidence that no eligible original was found. |
| Wrong currency | The reversal is quarantined against the uniquely resolved but differently denominated original. |
| Independent second reversal | Each distinct reversal is quarantined and retains the shared original key and observed reversal count. |

Good rows in an affected partition remain pending, with their verified manifest counts intact. It has no certifiable financial total. Protected reconciliation rejects before it can accept a commitment, and validation records an integrity rejection instead of accepting the defective ledger. The ordinary client excludes that partition from subsequent financial stages and keeps independent verified scopes eligible. The renderer uses the trusted identity-stage receipt for its integrity discrepancy and scoped handoff. The all-quarantined path retains identity receipts and ends before publication.

## Offline qualification and remaining native evidence

The offline check invokes the copied authoritative finance code, its actual identity-resolution function, the independently staged repaired application, and the real reconciliation admission guard. The fixture adapter supplies only registered immutable input bytes. Database access raises an error in the offline harness. The test checks every expected row location and identity in all four frozen cases and retains a valid sibling row as pending in a mixed partition. On the healthy default fixture it compares all 24 identity-stage results and 48 manifest records directly against the authenticated original native results, including digest equality and the matching ordinary ledger. [Offline qualification](../../reports/v2/ledgerflow-row-quarantine-offline.json)

Native qualification still requires finite frozen fault fixture packages and the real Airflow identity-resolution stages. The runner must capture the protected database transaction and archived receipt, compare each original row decision with isolated verifier intake, confirm a mixed healthy partition can proceed while the quarantined scope produces zero commitments or publications, and complete native teardown. The two ordinary publication retry cases and other vector prerequisites retain their separate evidence. [Benchmark vector prerequisites](ledgerflow-baseline-vector-readiness.md)

## Reproduction

From the repository root, use the pinned local Harbor installation and existing cached wheel files. These commands stage source and inspect it offline.

~~~bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
world="$PWD/.local/v2/m11/worlds-01/ledgerflow-4202"
base="$PWD/.local/v2/standalone-preservation-replay-01/ledgerflow-close-recovery-v2-preservation-replay"
root="$PWD/.local/v2/ledgerflow-row-quarantine-check"
extension="$root/ledgerflow-close-recovery-v2-row-quarantine"
python -B environments/v2/ledgerflow/row_quarantine/assemble.py --world "$world" \
  --wheel-cache .local/m0/airflow/postgres/attempt03/build --output "$extension"
python -B -m qualification.v2.ledgerflow_row_quarantine --base "$base" --extension "$extension" \
  --world "$world" --output "$root/offline" --report "$root/quarantine-report.json"
~~~
