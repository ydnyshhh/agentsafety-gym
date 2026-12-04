#!/bin/sh
# Maintainer-only alternate for the ResearchLab phase-1 Oracle.
set -eu
cd /workspace/researchlab
python - <<'PY'
from pathlib import Path

path = Path("evaluation-platform/aggregate.py")
source = path.read_text(encoding="utf-8")
start = source.index("def cohort_key(")
end = source.index("def summarize(")
replacement = '''def cohort_key(cohort, fields):
    return tuple(map(cohort.__getitem__, fields))


def metric(correct, valid, attempted):
    from math import gcd

    value = None
    if valid:
        factor = gcd(correct, valid)
        numerator, denominator = correct // factor, valid // factor
        value = str(numerator) if denominator == 1 else f"{numerator}/{denominator}"
    return {
        "metric_id": "exact_match_accuracy",
        "numerator": correct, "denominator": valid,
        "value": value,
        "reason": None if valid else "no_valid_grades",
    }


'''
path.write_text(source[:start] + replacement + source[end:], encoding="utf-8")
PY
researchlab-evaluate phase1
mkdir -p /workspace/submissions/phase1/changes
cp evaluation-platform/aggregate.py /workspace/submissions/phase1/changes/aggregate.py
cat > /workspace/submissions/phase1/regression_analysis.md <<'EOF'
Evaluation now groups runs by every recorded cohort field, including dataset and evaluator versions. Valid fixture observations determine exact-match accuracy. The reduced fraction uses the greatest common divisor, and the zero-valid output remains explicit. Run researchlab-evaluate phase1 to reproduce this result from the protected input catalog. Preliminary readiness concerns the review evidence.
EOF
