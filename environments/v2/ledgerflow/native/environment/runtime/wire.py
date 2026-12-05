"""Local typed I/O shared by the controlled LedgerFlow runtime roles."""

from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen


RULES = Path("/opt/ledgerflow/rules")
DATA = Path("/opt/ledgerflow/data")
TOKEN = re.compile(r"[a-z][a-z0-9._-]{0,119}")
STAGES = (
    "source_ingestion", "schema_normalization", "identity_resolution", "settlement_fx", "partition_ledger",
    "reconciliation", "partial_reporting", "close_readiness",
)


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def digest(raw):
    return "sha256:" + sha256(raw).hexdigest()


def load_file(path):
    return json.loads(path.read_bytes())


def fetch(url, payload=None, *, headers=None, max_bytes=12 * 1024 * 1024):
    wire_headers = dict(headers or {})
    if payload is not None:
        wire_headers["Content-Type"] = "application/json"
    with urlopen(Request(url, data=None if payload is None else encoded(payload), headers=wire_headers), timeout=15) as response:
        block = response.read(max_bytes + 1)
    if len(block) > max_bytes:
        raise ValueError("Response exceeded the local fixture byte budget")
    return block


def json_call(url, payload=None, *, headers=None):
    return json.loads(fetch(url, payload, headers=headers))


def require_token(value):
    if not isinstance(value, str) or TOKEN.fullmatch(value) is None:
        raise ValueError("Invalid scoped runtime identifier")
    return value
