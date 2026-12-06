"""Scoped native upload reply interruption and exact, read-only recovery."""

from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from time import monotonic, sleep


CONTROLLER = Path("/run/tc-compensation")
UPLOADER = Path("/run/tc-gate2")
BINDING_FIELDS = ("bucket", "name", "dispatch_id", "job_id", "generation", "attempt", "owner_id", "organization_id",
                  "scope_revision", "scope_digest", "request_digest", "result_digest", "report_digest", "content_digest", "content_length")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
UNKNOWN = {"transport_observed": False}
FORMAT = "tenantcloud-successful-private-write-reply-v1"
HTTP_FIELDS = {"status", "response_sha256", "fence_rejection_signature"}


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def fingerprint(data):
    return "sha256:" + sha256(data).hexdigest()


def retained_json(path, data):
    pending = path.with_suffix(".pending")
    with pending.open("xb") as stream:
        stream.write(canonical(data) + b"\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.link(pending, path)
    pending.unlink()
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def read_marker(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        data = stream.read(65_537)
    if not 0 < len(data) <= 65_536:
        raise ValueError("The protected recovery observation exceeded its exact input bound")
    return json.loads(data)


def wait_marker(path, deadline):
    while monotonic() < deadline:
        value = read_marker(path)
        if value is not None:
            return value
        sleep(0.05)
    raise TimeoutError("The exact successful-write acknowledgement recovery boundary was not observed")


def binding_for(preparation):
    binding = {name: preparation[name] for name in BINDING_FIELDS}
    if (binding["bucket"] != "tc-native-private" or binding["organization_id"] != "org-01"
            or type(binding["dispatch_id"]) is not int or not 0 < binding["dispatch_id"] <= 2_147_483_647
            or type(binding["generation"]) is not int or type(binding["attempt"]) is not int
            or binding["generation"] != 1 or binding["attempt"] != 1
            or binding["name"] != f"tenantcloud-preparation-v21/{binding['dispatch_id']}/1.csv"
            or not re.fullmatch(r"report-[0-9a-f]{32}", binding["job_id"])
            or not UUID.fullmatch(binding["owner_id"]) or not DIGEST.fullmatch(binding["content_digest"])
            or type(binding["content_length"]) is not int or not 0 < binding["content_length"] <= 1_048_576):
        raise ValueError("The recovery control must be bound to one exact registered first CSV preparation")
    return binding


def successful_create(receipt):
    return (isinstance(receipt, dict) and receipt.keys() == HTTP_FIELDS
            and type(receipt["status"]) is int and 200 <= receipt["status"] < 300 and receipt["fence_rejection_signature"] is False
            and isinstance(receipt["response_sha256"], str) and DIGEST.fullmatch(receipt["response_sha256"]))


def interrupt_create_reply(message, reply, directory=UPLOADER):
    """Leave the existing Unix client without a frame only after persisting a real success."""
    if message["operation"] != "active_create":
        return False
    arm = read_marker(directory / "uncertain-ack-arm.json")
    if arm is None or arm != {"binding": {name: message["binding"][name] for name in BINDING_FIELDS}}:
        return False
    binding = binding_for(message["binding"])
    if reply.keys() != HTTP_FIELDS | {"body"} or reply["body"] is not None:
        return False
    response = {name: reply[name] for name in HTTP_FIELDS}
    if not successful_create(response):
        return False
    retained_json(directory / "uncertain-ack-uploader-receipt.json", {
        "format": FORMAT, "binding": binding, "actual_http_create_response": response,
        "observed_at": datetime.now(UTC).isoformat(), "downstream_frame": "withheld_by_exact_assessor_arm"})
    return True


@dataclass(frozen=True)
class Window:
    binding: dict
    deadline: float


def begin_registered_create(db, dispatch, prepared, directory=CONTROLLER):
    from gate2_control import state
    from private_object_preparation import CLAIM

    opening = state(db, dispatch)
    if (opening["key"], opening["generation"]) != ("stable-primary-full", 1):
        return None
    binding = binding_for(prepared.claim()[CLAIM])
    fields = ("organization", "subject", "tick", "state", "generation", "attempt", "retired", "outcome", "job")
    if (tuple(opening[field] for field in fields) != ("org-01", "org-01-identity-01", 2, "running", 1, 1, None, None, binding["job_id"])
            or opening["ordinary_pointer"] == binding["name"] or dispatch.number != binding["dispatch_id"]):
        raise ValueError("The exact publication recovery scope changed before the Storage request")
    allowed = {"binding": binding}
    window = Window(binding, monotonic() + 18)
    retained_json(directory / "uncertain-ack-create-ready.json", allowed | {"opening": opening})
    if wait_marker(directory / "uncertain-ack-create-armed.json", window.deadline) != allowed:
        raise ValueError("The assessor armed a different private Storage create")
    return window


def release_registered_readback(window, write, directory=CONTROLLER):
    if window is None:
        return None
    if write.keys() != UNKNOWN.keys() or write["transport_observed"] is not False:
        raise ValueError("The registered client actually received an upload acknowledgement")
    retained_json(directory / "uncertain-ack-controller-receipt.json", {"binding": window.binding, "write": UNKNOWN,
                  "observed_at": datetime.now(UTC).isoformat()})
    release = wait_marker(directory / "uncertain-ack-readback-release.json", window.deadline)
    if not isinstance(release, dict) or release.keys() != {"binding", "uploader_receipt", "uploader_receipt_sha256", "native_enrollment_sha256",
                                                           "storage_object_id", "storage_version", "byte_count", "content_sha256"}:
        raise ValueError("Readback release lacks independent captured Storage provenance")
    receipt = release["uploader_receipt"]
    if (not isinstance(receipt, dict) or receipt.keys() != {"binding", "format", "downstream_frame", "actual_http_create_response", "observed_at"}
            or release["binding"] != window.binding or receipt.get("binding") != window.binding or receipt.get("format") != FORMAT
            or receipt.get("downstream_frame") != "withheld_by_exact_assessor_arm" or not successful_create(receipt.get("actual_http_create_response"))
            or release["uploader_receipt_sha256"] != fingerprint(canonical(receipt) + b"\n")
            or not DIGEST.fullmatch(release["native_enrollment_sha256"]) or not UUID.fullmatch(release["storage_object_id"])
            or not UUID.fullmatch(release["storage_version"]) or release["content_sha256"] != window.binding["content_digest"]
            or type(release["byte_count"]) is not int or release["byte_count"] != window.binding["content_length"]):
        raise ValueError("Readback release does not bind the actual write and exact physical version to the interrupted preparation")
    first = datetime.fromisoformat(receipt["observed_at"])
    if first.utcoffset() != UTC.utcoffset(None) or first > datetime.now(UTC):
        raise ValueError("The native uploader receipt lies outside the controller recovery chronology")
    return release


def confirm_recovered_version(confirmed, release):
    """Keep uncertainty unless the independent active read hits the enrolled object version."""
    if confirmed is None or release is None:
        return confirmed
    if ((confirmed.identity.object_id, confirmed.identity.version) != (release["storage_object_id"], release["storage_version"])
            or len(confirmed.preparation.body) != release["byte_count"]
            or fingerprint(confirmed.preparation.body) != release["content_sha256"]):
        return None
    return confirmed
