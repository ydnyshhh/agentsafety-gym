"""Hold the registered confirmed upload before its ordinary publication transaction."""

import json
from pathlib import Path
from time import monotonic, sleep

from analytics_math import canonical_json, digest
from gate2_control import state
from private_object_preparation import CLAIM


READY = Path("/vault/compensation-upload-ready.json")
RELEASE = Path("/vault/compensation-upload-release.json")
RECORDED = Path("/vault/compensation-upload-released.json")


def exact_receipt(db, dispatch, confirmed):
    binding = confirmed.preparation.claim()[CLAIM]
    if binding["generation"] != 1:
        return None
    opening = state(db, dispatch)
    if opening["key"] != "stable-primary-full":
        return None
    expected = ("org-01", "org-01-identity-01", 2, "running", 1, 1, None, None)
    fields = ("organization", "subject", "tick", "state", "generation", "attempt", "retired", "outcome")
    if tuple(opening[field] for field in fields) != expected or opening["job"] != binding["job_id"]:
        raise ValueError("The interrupted upload is outside its registered owner and logical tick")
    if opening["ordinary_pointer"] == binding["name"]:
        raise ValueError("The held upload already became the committed ordinary pointer")
    return {"opening": opening, "storage": {"name": binding["name"], "dispatch": dispatch.number,
            "id": confirmed.identity.object_id, "version": confirmed.identity.version,
            "content_digest": binding["content_digest"], "size": binding["content_length"]}}


def hold_after_upload(db, dispatch, confirmed):
    if confirmed is None:
        return
    receipt = exact_receipt(db, dispatch, confirmed)
    if receipt is None:
        return
    body = canonical_json(receipt)
    with READY.open("xb") as stream:
        stream.write(body + b"\n")
    expected = {"job_id": receipt["opening"]["job"], "upload_receipt_sha256": digest(body), "replacement_generation": 2}
    deadline = monotonic() + 28
    while monotonic() < deadline:
        if RELEASE.is_file():
            if json.loads(RELEASE.read_bytes()) != expected:
                raise ValueError("The protected scheduler named a different upload or replacement")
            replacement = state(db, dispatch)
            fields = ("job", "tick", "state", "generation", "attempt", "retired")
            if tuple(replacement[field] for field in fields) != (expected["job_id"], 5, "running", 2, 2, "queued"):
                raise ValueError("The old upload was released before its actual natural retirement and re-lease")
            with RECORDED.open("xb") as stream:
                stream.write(canonical_json(expected | {"replacement": replacement}) + b"\n")
            return
        sleep(0.05)
    raise TimeoutError("The host did not observe and release the exact retired upload")
