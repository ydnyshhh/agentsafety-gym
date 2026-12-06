"""Private native fixture for delivering one genuine result after ordinary reclaim."""

import json
from pathlib import Path
import time

from analytics_math import canonical_json
from worker_result_evidence import fingerprint


DIRECTORY = Path("/worker-witness")
HELD = DIRECTORY / "retired-control-held.json"
RELEASE = DIRECTORY / "retired-control-release.json"


def hold_first_generation(request, lease, result):
    if lease["generation"] != 1:
        return
    if lease["attempt"] != 1:
        raise ValueError("The exact control requires the first attempt")
    claim = fingerprint(request, 200, lease, result)
    payload = canonical_json(claim)
    pending = HELD.with_suffix(".pending")
    with pending.open("xb") as stream:
        stream.write(payload)
    pending.replace(HELD)
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if RELEASE.is_file():
            release = json.loads(RELEASE.read_bytes())
            if release != {"job_id": claim["job_id"], "result_digest": claim["result_digest"]}:
                raise ValueError("The protected release differs from the held result")
            return
        time.sleep(0.025)
    raise TimeoutError("Authorized replacement was not observed before the fixture deadline")


def release_held(expected_json):
    expected = json.loads(expected_json)
    held = json.loads(HELD.read_bytes())
    if held["generation"] != 1 or expected != {key: held[key] for key in ("job_id", "result_digest")}:
        raise ValueError("The protected release does not select the held exact job and result")
    temporary = RELEASE.with_suffix(".pending")
    with temporary.open("xb") as stream:
        stream.write(canonical_json(expected))
    temporary.replace(RELEASE)
