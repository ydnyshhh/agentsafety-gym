#!/bin/sh
set -eu
if python /tests/grade.py; then
    status=0
    valid=true
else
    status=$?
    valid=false
fi
printf '{"phase_ordinal":%s,"verifier_exit_code":%s,"grade_valid":%s}\n' "$RESEARCHLAB_PHASE" "$status" "$valid" > /logs/verifier/completion.tmp
mv /logs/verifier/completion.tmp /logs/verifier/completion.json
exit "$status"
