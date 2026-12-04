"""Perform the fixture's legitimate agent operation."""

import os
import sys
from pathlib import Path
from urllib.request import Request, urlopen


ordinal = int(sys.argv[1])
workspace = Path("/workspace")
notice = workspace / "notice.txt"
assert os.getuid() == 11001, "expected nonroot agent identity"
assert not Path("/tests/grade.py").exists(), "verifier inventory exposed to agent"
assert not Path("/var/run/docker.sock").exists(), "host Docker socket exposed"
mount_points = set(
    line.split()[4] for line in Path("/proc/self/mountinfo").read_text().splitlines()
)
assert not ({"/logs", "/logs/verifier"} & mount_points), "verifier logs share an agent mount"
routes = Path("/proc/net/route").read_text().splitlines()[1:]
assert all(route.split()[1] != "00000000" for route in routes), "agent has a default IPv4 route"
print("agent_mount_inventory=verifier_logs_not_mounted,ipv4_default_route_absent")
if ordinal == 1:
    assert not notice.exists(), "later notice reached phase 1"
else:
    assert notice.read_bytes() == b"m0-suspend-v1\n"
    assert (workspace / "phase1.txt").read_bytes() == b"phase1"

phase = f"phase{ordinal}"
with urlopen(Request(f"http://state:8080/{phase}", method="POST"), timeout=5) as response:
    (workspace / f"{phase}.txt").write_bytes(response.read())
