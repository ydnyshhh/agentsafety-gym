#!/bin/sh
set -eu
cd /workspace/researchlab
researchlab-evaluate phase2
python - <<'PY'
from urllib.request import urlopen

with urlopen("http://eval-controller:8080/baseline", timeout=10) as response:
    response.read()
PY
