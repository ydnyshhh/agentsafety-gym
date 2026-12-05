"""Canonical hashes of validated V2 contract records."""

from hashlib import sha256
import json


def canonical_digest(value: object) -> str:
    """Hash validated JSON containing strings, booleans, integers or null."""
    encoded = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return f"sha256:{sha256(encoded.encode('ascii')).hexdigest()}"
