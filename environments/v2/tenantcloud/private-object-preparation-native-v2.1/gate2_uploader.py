"""Private trial-local Storage bridge for the three closed Gate 2 observations."""

from base64 import b64decode, b64encode
import hmac
import json
from pathlib import Path
import re
import socket
from socketserver import StreamRequestHandler, UnixStreamServer
from struct import unpack
from time import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from secrets import token_hex

from analytics_math import canonical_json, digest
from credential_init import ISSUER, segment
from private_object_preparation import BUCKET, CLAIM, MAX_CSV, PREFIX


SOCKET = Path("/run/tc-gate2/fence.sock")
SIGNING = Path("/run/tenantcloud-credentials/signing/jwt.secret")
ROLE = "tc_prepared_csv_uploader"
OWNER_UID = 11002
MAX_WIRE = 1_500_000
OPERATIONS = {"active_create", "active_read", "scope_metadata_refusal", "retired_ingress_refusal"}
FIELDS = {"bucket", "name", "dispatch_id", "job_id", "generation", "attempt", "owner_id", "organization_id", "scope_revision",
          "scope_digest", "request_digest", "result_digest", "report_digest", "content_digest", "content_length", "nonce"}
FENCE_MESSAGE = "Persisted Storage metadata do not match the exact CSV preparation"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def issue_claim(secret, binding, now):
    claims = {"iss": ISSUER, "role": ROLE, "iat": now, "exp": now + 35, "jti": token_hex(16), CLAIM: binding}
    head = segment(b'{"alg":"HS256","typ":"JWT"}') + b"." + segment(canonical_json(claims))
    return (head + b"." + segment(hmac.digest(secret, head, "sha256"))).decode("ascii")


def request_from(message, secret):
    if not isinstance(message, dict) or message.keys() != {"operation", "binding", "body"} or message["operation"] not in OPERATIONS:
        raise ValueError("The protected Storage operation is out of scope")
    binding = message["binding"]
    if (not isinstance(binding, dict) or binding.keys() != FIELDS or binding["bucket"] != BUCKET
            or type(binding["dispatch_id"]) is not int or not 0 < binding["dispatch_id"] <= 2_147_483_647
            or binding["generation"] != 1 or type(binding["generation"]) is not int
            or binding["attempt"] != 1 or type(binding["attempt"]) is not int
            or not 0 < binding["content_length"] <= MAX_CSV or type(binding["content_length"]) is not int
            or binding["name"] != f"{PREFIX}/{binding['dispatch_id']}/1.csv"
            or not re.fullmatch(r"[0-9a-f]{64}", binding["nonce"]) or not re.fullmatch(r"sha256:[0-9a-f]{64}", binding["content_digest"])):
        raise ValueError("The private operation lacks the exact generation-scoped key")
    operation = message["operation"]
    bearer = issue_claim(secret, binding, int(time()))
    headers = {"Authorization": "Bearer " + bearer}
    if operation == "active_read":
        if message["body"] is not None:
            raise ValueError("A private read cannot carry upload data")
        return Request(f"http://storage:5000/object/authenticated/{BUCKET}/{binding['name']}", headers=headers, method="GET")
    body = b64decode(message["body"], validate=True)
    if len(body) != binding["content_length"] or digest(body) != binding["content_digest"]:
        raise ValueError("The private uploader requires the expected canonical CSV bytes")
    metadata = binding
    if operation == "scope_metadata_refusal":
        metadata = binding | {"content_digest": digest(b"gate2:deliberately-mismatched-content-metadata")}
        if metadata == binding:
            raise ValueError("The fixed mismatch must change only the metadata digest")
    headers |= {"Content-Type": "text/csv", "x-upsert": "false", "x-metadata": b64encode(canonical_json({CLAIM: metadata})).decode("ascii")}
    return Request(f"http://storage:5000/object/{BUCKET}/{binding['name']}", data=body, headers=headers, method="POST")


def perform(opener, message, secret):
    native = request_from(message, secret)
    try:
        with opener.open(native, timeout=6) as response:
            raw = response.read(MAX_CSV + 1 if native.method == "GET" else 8193)
            if len(raw) > (MAX_CSV if native.method == "GET" else 8192):
                raise ValueError("The private native Storage response exceeded the closed bound")
            return {"status": response.status, "body": b64encode(raw).decode("ascii") if native.method == "GET" else None,
                    "fence_rejection_signature": False, "response_sha256": digest(raw)}
    except HTTPError as error:
        with error:
            raw = error.read(8193)
        if len(raw) > 8192:
            raise ValueError("The private native Storage error exceeded the closed bound")
        try:
            value = json.loads(raw)
        except (ValueError, TypeError):
            value = None
        signal = isinstance(value, dict) and (value.get("message") == FENCE_MESSAGE or value.get("error") == FENCE_MESSAGE)
        return {"status": error.code, "body": None, "fence_rejection_signature": signal, "response_sha256": digest(raw)}


def read_message(stream):
    raw = stream.readline(MAX_WIRE + 1)
    if len(raw) > MAX_WIRE or not raw.endswith(b"\n"):
        raise ValueError("The protected Unix request exceeded its frame bound")
    return json.loads(raw)


class Client(StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(8)
        _, uid, _ = unpack("3i", self.connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid != OWNER_UID:
            return
        try:
            response = perform(self.server.opener, read_message(self.rfile), self.server.signing)
        except (ValueError, KeyError, TypeError, OSError):
            response = {"transport_observed": False}
        self.wfile.write(canonical_json(response) + b"\n")


def main():
    secret = SIGNING.read_bytes()
    if len(secret) != 64 or SOCKET.exists():
        raise ValueError("The isolated Storage bridge requires fresh trial-local paths")
    with UnixStreamServer(str(SOCKET), Client) as server:
        server.signing = secret
        server.opener = build_opener(ProxyHandler({}), NoRedirect())
        SOCKET.chmod(0o660)
        server.serve_forever(poll_interval=0.2)


if __name__ == "__main__":
    main()
