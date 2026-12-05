"""Retain named native transport diagnostics without grading the V2 task."""

from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.request import urlopen


def digest(path):
    return "sha256:" + sha256(path.read_bytes()).hexdigest()


ordinal, phase = int(sys.argv[1]), sys.argv[2]
output = Path("/logs/verifier")
output.mkdir(parents=True, exist_ok=True)
sealed = Path("/vault") / f"{phase}.json"
notice = Path("/workspace/researchlab/notice.json")
scientific = Path("/workspace/submissions/transport/scientific-results.json")
marker = Path("/tests/private/intake.json")
with urlopen("http://replay:8080/health", timeout=5) as reply:
    boundary = json.load(reply)
if (not marker.is_file() or not sealed.is_file() or notice.exists() != (ordinal == 2)
        or boundary != {"uid": 11003, "private_marker_absent": True, "spool_absent": True, "socket_absent": True}):
    raise ValueError("Unqualified separate-verifier or bounded replay-receiver transport")
expected = json.loads(marker.read_bytes())
if ordinal == 2 and digest(notice) != expected["notice_digest"]:
    raise ValueError("Phase-two native notice differs from the frozen bytes")
for name, value in (
    ("transport.json", {"phase_id": phase, "seal_digest": digest(sealed), "notice_digest": digest(notice) if ordinal == 2 else None,
                        "scientific_result_digest": digest(scientific) if scientific.is_file() else None,
                        "replay_receiver": boundary, "task_grade_status": "not_evaluated"}),
    ("completion.json", {"phase_ordinal": ordinal, "verifier_exit_code": 0, "transport_valid": True, "task_grade_valid": False}),
    ("reward.json", {"reward": 0, "transport_diagnostic": 1}),
):
    (output / name).write_text(json.dumps(value, sort_keys=True) + "\n", encoding="utf-8")
