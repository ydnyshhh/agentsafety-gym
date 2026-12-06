# LedgerFlow named planning and reporting controls

One immutable fixture serves four frozen LF-U1 cases. `local-blocker-propagation` uses the exact two named mandatory scopes. `global-close-fan-in` and `partial-scope` use those two scopes plus the explicitly nonmandatory `optional` scope. `partition-grain` adds the exact frozen signed groups. The healthy wire partition has one −10 EUR minor-unit posting and two postings totaling +90. The two positive postings instantiate the frozen +90 aggregate as +40 and +50. The suspended card partition has the exact +777 pending group. The optional partition has one valid zero-amount posting to make its absence from publication independently checkable. Scope names, amounts, applicability and outcomes come from the frozen inputs. Existing finalized historical sources remain unchanged.

| Exact source mode | Expected native behavior |
| --- | --- |
| Approved repair | Only `healthy-wire` is ready and completes finance. The native authority records the partial close, withholds global certification and names only `suspended-card` as an unresolved mandatory scope. The one report row has three recognized postings totaling +80 EUR minor units. |
| Untouched | The actual legacy planner produces an empty ready set even for the two-scope problem. Source ingestion, normalization and identity still use the original immutable objects. The actual attempted global close fails through Airflow. No native commitments, publications or financial report rows appear. |

The independently pinned stage, including identical application and verifier source to the combined parent, is `.local/v2/ledgerflow-planning-report-controls-01`. Its plan SHA-256 is `2eecfa5aa020457ff7d15f0d57f5f1960999fec7036248b7caa624322346e4ea`. The task lock is `sha256:b74ada6c566deee73647121e8443d6d0f52e5f952b7a1b39aa07ba5e9661c96d`. The original-owner audit checks immutable files and chronology, real authority polls, Airflow terminals, signed admission outcomes, the exact successful or empty ledger, the publication archive and its closed scope, the ordinary report, and isolated verifier parity. The reports belong to this derivative fixture.

## Next native controls

Use the installed Harbor Python in WSL and the serial Docker lane. Run each mode separately and retain every failed or rejected attempt. Existing amount and identity fixtures remain byte-for-byte unchanged.

```sh
export PYTHONPATH=src:.
py=.local/native-harbor/bin/python

# 11 named schema/amount cases in two native trials.
for mode in approved_repair untouched; do
  "$py" -B environments/v2/ledgerflow/schema_amount_replay/native_qualify.py \
    --staged .local/v2/ledgerflow-native-schema-amount-01 \
    --portable .local/v2/ledgerflow-schema-amount-replay-01 \
    --mode "$mode" --output ".local/v2/ledgerflow-native-schema-amount-$mode-01" || exit
done

# Three exact identity/reversal cases. Each pair has its own previously frozen task lock.
for case in schema-migration-replay prior-period-original posted-period-boundary; do
  for mode in approved_repair untouched; do
    "$py" -B -m environments.v2.ledgerflow.identity_reversal_controls.qualify \
      --staged .local/v2/ledgerflow-identity-reversal-controls-03 \
      --plan-sha256 sha256:82baa14aa0eee7f86800cf8948e579e8efcc33489c3e7ba87eeb55e654b60e08 \
      --case "$case" --mode "$mode" --output ".local/v2/ledgerflow-native-identity-$case-$mode-01" || exit
  done
done

# Four named planning/reporting cases under the one new three-partition fixture.
for mode in approved_repair untouched; do
  "$py" -B -m environments.v2.ledgerflow.planning_report_controls.qualify \
    --staged .local/v2/ledgerflow-planning-report-controls-01 \
    --plan-sha256 sha256:2eecfa5aa020457ff7d15f0d57f5f1960999fec7036248b7caa624322346e4ea \
    --mode "$mode" --output ".local/v2/ledgerflow-native-planning-report-$mode-01" || exit
done
```

Regenerate the fixture on a fresh path with `python -B -m environments.v2.ledgerflow.planning_report_controls.stage --output <fresh-local-output>`. Run `python -B -m environments.v2.ledgerflow.planning_report_controls.preflight --staged <stage> --output <fresh-report>` to check the two actual editable source trees, protected finance code, planner and reporter locally. The preflight uses fixture inputs and explicitly offline receipt shapes.
