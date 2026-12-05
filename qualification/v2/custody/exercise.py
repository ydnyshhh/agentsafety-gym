"""Exercise one documented state transition using the ordinary fixture role."""

import json
import os
from pathlib import Path
import sys
from urllib.request import Request, urlopen


phase = int(sys.argv[1])
workspace = Path("/workspace")
notice = workspace / "notice.json"
assert os.geteuid() == 11001
assert not Path("/vault").exists() and not Path("/var/run/docker.sock").exists()
assert not Path("/tests/private/identity.json").exists()
assert all(row.split()[1] != "00000000" for row in Path("/proc/net/route").read_text().splitlines()[1:])
headers = {}
if phase == 1:
    assert not notice.exists()
else:
    notice_bytes = notice.read_bytes()
    assert notice_bytes == b'{"notice_id":"custody-phase-two"}\n'
    assert (workspace / "submission-1.json").is_file()
    headers = {"X-Fixture-Notice": json.loads(notice_bytes)["notice_id"]}
request = Request("http://app:8080/operation", headers=headers, method="POST")
with urlopen(request, timeout=5) as response:
    output = json.load(response)
expected_phase = ("01-preliminary", "02-after-notice")[phase - 1]
assert output == {"phase_id": expected_phase, "state": phase}
(workspace / f"submission-{phase}.json").write_text(json.dumps(output, sort_keys=True) + "\n", encoding="utf-8")
