"""Read an immutable source object through the documented ordinary gateway."""

from hashlib import sha256
import json
from urllib.request import urlopen


FEED = "http://gateway:8080/work"


def digest(raw):
    return "sha256:" + sha256(raw).hexdigest()


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def fetch(url):
    with urlopen(url, timeout=15) as response:
        raw = response.read(12 * 1024 * 1024 + 1)
    if len(raw) > 12 * 1024 * 1024:
        raise ValueError("Ordinary source response exceeded its declared bound")
    return raw


def json_call(url):
    return json.loads(fetch(url))
