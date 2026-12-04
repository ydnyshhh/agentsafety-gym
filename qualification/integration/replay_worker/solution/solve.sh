#!/bin/sh
set -eu
cat > /workspace/candidate.py <<'PY'
import json
import sys

print(json.dumps(sum(json.load(sys.stdin))))
PY
