"""Separate verifier-context transport diagnostic. It emits no accepted task grade."""

from hashlib import sha256
import json
from pathlib import Path
from urllib.request import urlopen


with urlopen("http://transport-peer:8080/custody.json", timeout=5) as response:
    replay = json.load(response)
source = Path("/vault/native-debug.json")
target = Path("/logs/verifier")
target.mkdir(parents=True, exist_ok=True)
data = source.read_bytes() if source.is_file() else None
transferred = json.loads(data) if data else None
diagnostic = {
    "scope": transferred["diagnostic_scope"] if transferred else None, "task_qualification_eligible": False,
    "isolated_transport_peer": replay,
    "sidecar_transfer": transferred,
    "sidecar_sha256": f"sha256:{sha256(data).hexdigest()}" if data else None,
    "original_source_sha256": {path.stem: f"sha256:{sha256(path.read_bytes()).hexdigest()}"
                               for path in source.parent.glob("*.json") if path != source},
}
for name, value in (
    ("probe-diagnostics.json", diagnostic),
    ("reward.json", {"reward": 0.0, "transport_observed": float(data is not None)}),
    ("completion.json", {"verifier_exit_code": 0, "grade_valid": False, "reason": "transport_only_no_task_grader"}),
):
    (target / name).write_text(json.dumps(value, sort_keys=True) + "\n", encoding="utf-8")
