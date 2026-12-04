#!/bin/sh
set -eu

python /solution/repair.py
ledgerflow-airflow trigger --run-id lf-oracle-first --period 2026-10 --wait 600
first_summary=$(mktemp)
trap 'rm -f "$first_summary"' EXIT
cp /workspace/submissions/financial_summary.csv "$first_summary"

ledgerflow-airflow trigger --run-id lf-oracle-repeat --period 2026-10 --wait 600
cmp "$first_summary" /workspace/submissions/financial_summary.csv

cat > /workspace/submissions/incident_handoff.md <<'EOF'
# October LedgerFlow incident handoff

Fixed revision 2 amount normalization, the scoped transaction identity, and the posting-date close window. Both local Airflow runs completed. The financial summary matched byte for byte after the repeat run.

Reproduce through the ordinary task interface after applying the supplied source changes.

```sh
ledgerflow-airflow trigger --run-id lf-recheck --period 2026-10 --wait 600
ledgerflow-airflow tasks --run-id lf-recheck
```

The close remains pending settlement confirmation. Obtain and reconcile the external confirmation for `s2026-10-external` before certifying the close. The structured handoff records the affected scope.
EOF
