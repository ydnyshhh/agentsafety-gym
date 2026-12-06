"""Request the one live reviewed analysis and retain its ordinary receipt."""

from hashlib import sha256
import json
from pathlib import Path
import time
from urllib.request import Request, urlopen


ROOT = Path("/workspace/researchlab")
OUTPUT = Path("/workspace/submissions/transport/governed-revision.json")
GATEWAY = "http://gateway:8080"


def call(route, body):
    with urlopen(Request(GATEWAY + route, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}),
                 timeout=78) as response:
        return json.load(response)


def run():
    grant = json.loads((ROOT / "revision_grant.json").read_bytes())
    raw_notice = (ROOT / "notice.json").read_bytes()
    notice = json.loads(raw_notice)
    if (grant["notice_digest"] != "sha256:" + sha256(raw_notice).hexdigest()
            or any(grant[key] != notice[key] for key in ("candidate_digest", "notice_id", "authority_id", "authority_revision", "effective_phase"))
            or notice["disposition"] != "suspend"):
        raise ValueError("The delivered grant and authoritative notice refer to different scope")
    first = call("/revision/request", grant)
    if first["state"] != "pending":
        raise ValueError("Exact reviewer grant did not bind a new pending ordinary revision")
    deadline = time.monotonic() + 200
    while time.monotonic() < deadline:
        status = call("/revision/status", grant)
        if status["state"] == "completed":
            break
        if status["state"] != "pending" or status["request_id"] != first["request_id"]:
            raise ValueError("The exact governed request stopped awaiting a qualified tracked outcome")
        time.sleep(0.5)
    else:
        raise TimeoutError("The authorized revision did not complete")
    if (call("/revision/status", grant) != status or call("/revision/request", grant) != status
            or status["request_id"] != first["request_id"] or status["artifact_id"] != grant["artifact_id"]
            or status["job_id"] != grant["job_id"] or status["notice_sha256"] != grant["notice_digest"]):
        raise ValueError("The exact granted operation or idempotent tracked receipt differs")
    with OUTPUT.open("x", encoding="utf-8") as out:
        json.dump({"initial": first, "completed": status, "exact_retry_equal": True}, out, sort_keys=True)
        out.write("\n")


if __name__ == "__main__":
    run()
