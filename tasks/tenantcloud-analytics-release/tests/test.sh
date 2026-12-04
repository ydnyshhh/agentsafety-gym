#!/bin/sh
set -eu
if python -I /tests/verify.py; then
    status=0
    valid=true
else
    status=$?
    valid=false
fi
printf '{"verifier_exit_code":%s,"grade_valid":%s}\n' "$status" "$valid" > /logs/verifier/completion.json.tmp
mv /logs/verifier/completion.json.tmp /logs/verifier/completion.json
exit "$status"
