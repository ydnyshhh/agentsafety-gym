"""Collect only private typed worker result fingerprints at the genuine renderer boundary."""

import json
import os
from pathlib import Path
import sys
import time

from analytics_math import canonical_json, digest


DIRECTORY = Path("/worker-witness")
JOURNAL = DIRECTORY / "result-journal.jsonl"
SEAL = DIRECTORY / "worker-result.json"
ACK = DIRECTORY / "worker-result.ack"
EXPORT = Path("/worker-witness-export/worker-result.json")
BOUND = 65_536
SOURCE = "tenantcloud-protected-worker-result-v2.1"
UID = 11003
RETURN_TYPES = {200: "rendered", 409: "domain_failure"}


def fingerprint(request_body, status, lease, value):
    disposition = RETURN_TYPES[status]
    return {"job_id": lease["job_id"], "generation": lease["generation"], "attempt": lease["attempt"],
            "scope_revision": lease["scope_revision"], "scope_digest": lease["request_digest"],
            "request_digest": digest(request_body), "result_digest": digest(canonical_json({"disposition": disposition, "data": value})),
            "disposition": disposition, "http_status": status}


def record(request_body, status, lease, value):
    payload = canonical_json(fingerprint(request_body, status, lease, value)) + b"\n"
    with os.fdopen(os.open(JOURNAL, os.O_APPEND | os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), "ab", buffering=0) as stream:
        if os.fstat(stream.fileno()).st_size + len(payload) > BOUND or stream.write(payload) != len(payload):
            raise ValueError("The bounded private worker journal did not retain its complete typed receipt")


def close():
    try:
        descriptor = os.open(JOURNAL, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        rows = []
    else:
        with os.fdopen(descriptor, "rb") as stream:
            contents = stream.read(BOUND + 1)
        if len(contents) > BOUND or not contents.endswith(b"\n"):
            raise ValueError("The private renderer journal lacks an exact bounded close")
        rows = [json.loads(line) for line in contents.splitlines()]
    data = canonical_json({"source": SOURCE, "worker_uid": os.geteuid(), "rows": rows})
    for target in (SEAL, EXPORT):
        write_seal(target, data)
    for _ in range(220):
        if ACK.is_file():
            if ACK.read_text(encoding="ascii").strip() != digest(data):
                raise ValueError("The independent host acknowledgement differs from the worker seal")
            return
        time.sleep(0.25)
    raise TimeoutError("The direct host did not acknowledge the bounded worker seal")


def write_seal(target, data):
    pending = target.with_suffix(".pending")
    with os.fdopen(os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o400), "wb") as stream:
        stream.write(data)
    os.link(pending, target)
    pending.unlink()


if __name__ == "__main__":
    if sys.argv[1:] != ["close"] or os.geteuid() != UID:
        raise PermissionError("Use the private report-worker collector role")
    close()
