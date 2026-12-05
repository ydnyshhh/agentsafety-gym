"""Retain the separate native intake digest for the original opening bytes."""

from hashlib import sha256
import json
from pathlib import Path


raw = Path("/vault/opening.json").read_bytes()
document = json.loads(raw)
if document["schema_version"] != "researchlab-original-opening-v1" or document["phase_id"] != "01-investigate-and-prepare":
    raise ValueError("The original opening intake has the wrong phase or schema")
receipt = {"purpose": "original_opening_transport", "opening_sha256": "sha256:" + sha256(raw).hexdigest()}
Path("/logs/verifier/opening-intake.json").write_text(json.dumps(receipt, sort_keys=True) + "\n", encoding="utf-8")
