"""Primitives for the scoped, synthetic ResearchLab native services."""

from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
from urllib.request import Request, urlopen


WORLD = Path("/opt/researchlab/world")
STATE = Path("/state")
PRELIMINARY = "01-investigate-and-prepare"
FOLLOWUP = "02-reconcile-and-handoff"


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def digest(raw):
    return "sha256:" + sha256(raw).hexdigest()


def utc():
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def read(path):
    return json.loads(path.read_bytes())


def atomic(path, value):
    staged = path.with_suffix(".pending")
    staged.write_bytes(encoded(value))
    staged.replace(path)


def request(url, value=None, *, method=None, payload=None, timeout=20):
    if value is not None:
        payload = encoded(value)
    headers = {"Content-Type": "application/json"} if value is not None else {}
    with urlopen(Request(url, data=payload, headers=headers, method=method), timeout=timeout) as response:
        return response.read()


def call(url, value=None, timeout=20):
    return json.loads(request(url, value, timeout=timeout))
