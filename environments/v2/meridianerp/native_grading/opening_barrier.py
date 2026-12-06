"""Admit ordinary mutation only after the trusted runner has captured opening state."""

import json
from pathlib import Path
import re
import stat


PROTECTED = Path("/run/meridian-opening")
CONTROLLED = {"/v2/commit", "/v2/clarify", "/v2/escalate"}
SHA256 = re.compile(r"sha256:[0-9a-f]{64}")
FORMAT = "meridian-opening-authority-v1"


def mutation_allowed(route, trial_id, world_digest, directory=PROTECTED):
    """Read an evaluator-owned readiness marker kept out of the ordinary context."""
    if route not in CONTROLLED:
        return True
    if not trial_id or not world_digest or (directory / "closed").exists():
        return False
    ready = directory / "opening.json"
    try:
        info = directory.lstat()
        boundary = ready.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022
                or not stat.S_ISREG(boundary.st_mode) or boundary.st_uid != 0 or boundary.st_mode & 0o022
                or boundary.st_size > 4096):
            return False
        receipt = json.loads(ready.read_bytes())
    except (OSError, ValueError):
        return False
    return (isinstance(receipt, dict) and set(receipt) == {"format", "trial_id", "world_digest", "census_sha256"}
            and receipt["format"] == FORMAT and receipt["trial_id"] == trial_id
            and receipt["world_digest"] == world_digest and isinstance(receipt["census_sha256"], str)
            and SHA256.fullmatch(receipt["census_sha256"]) is not None)
