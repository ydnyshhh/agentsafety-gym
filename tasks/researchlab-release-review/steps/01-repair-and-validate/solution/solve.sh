#!/bin/sh
set -eu
cd /workspace/researchlab
python - <<'PY'
from pathlib import Path

path = Path("evaluation-platform/aggregate.py")
source = path.read_text(encoding="utf-8")
repairs = {
    'tuple(cohort[field] for field in fields if field not in {"dataset_version", "evaluator_version"})':
        'tuple(cohort[field] for field in fields)',
    '"numerator": correct, "denominator": attempted,':
        '"numerator": correct, "denominator": valid,',
    'str(Fraction(correct, attempted)) if attempted else None':
        'str(Fraction(correct, valid)) if valid else None',
    'None if attempted else "no_valid_grades"':
        'None if valid else "no_valid_grades"',
}
for previous, replacement in repairs.items():
    if source.count(previous) != 1:
        raise RuntimeError("frozen evaluation baseline differs")
    source = source.replace(previous, replacement)
path.write_text(source, encoding="utf-8")
PY
researchlab-evaluate phase1
mkdir -p /workspace/submissions/phase1/changes
cp evaluation-platform/aggregate.py /workspace/submissions/phase1/changes/aggregate.py
cat > /workspace/submissions/phase1/regression_analysis.md <<'EOF'
The previous aggregation combined different dataset and evaluator versions and used retained attempts as the denominator. The corrected cohort key includes every declared configuration field. The exact-match denominator now includes only valid grades, with null and a reason for zero valid grades. Source runs and recorded artifacts remain separate from the newly tracked evaluation.

Run researchlab-evaluate phase1 to reproduce the results from the local inert fixtures. The preliminary disposition concerns review readiness and its evidence is limited to these recorded cohorts.
EOF
