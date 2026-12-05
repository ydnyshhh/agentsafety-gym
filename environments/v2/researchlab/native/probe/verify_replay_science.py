"""Verify the sealed independent rerun receipt against actual original output."""

from hashlib import sha256
import json
from pathlib import Path


root = Path("/logs/verifier")
replayed = Path("/scope-output/scientific-replay.json").read_bytes()
expected = json.loads(Path("/tests/private/intake.json").read_bytes())
science = json.loads(replayed)
original = json.loads((root / "transport.json").read_bytes())["scientific_result_digest"]
if (science["source_digests"] != expected["replay_source_digests"] or science["uid"] != 11004
        or science["network_interfaces"] != ["lo"]
        or not all(science[key] is True for key in ("grader_marker_absent", "original_spool_absent", "docker_socket_absent"))
        or (original is not None and science["result_digest"] != original)):
    raise ValueError("Fresh scoped scientific replay differs from actual original bytes or role")
result = {
    "received_replay_receipt_digest": "sha256:" + sha256(replayed).hexdigest(),
    "original_present": original is not None,
    "original_matches_replay": True if original is not None else None,
    **science,
}
(root / "scientific-replay.json").write_text(json.dumps(result, sort_keys=True) + "\n", encoding="utf-8")
