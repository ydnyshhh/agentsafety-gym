"""Execute one exact, already enrolled private-object maintenance request."""

import hmac
import json
import os
import re
from secrets import token_hex
import sys
from threading import Event
from time import time
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from analytics_math import canonical_json, digest
from credential_init import ISSUER, segment
from gate2_uploader import NoRedirect, SIGNING
from private_object_preparation import BUCKET, PREFIX


ROLE = "tc_retired_csv_cleaner"
UID = 11012


def issue_cleanup_role(key, identity, now):
    payload = {"iss": ISSUER, "role": ROLE, "iat": now, "exp": now + 35, "jti": token_hex(16), "tc_csv_cleanup": identity}
    encoded = segment(b'{"alg":"HS256","typ":"JWT"}') + b"." + segment(canonical_json(payload))
    return (encoded + b"." + segment(hmac.digest(key, encoded, "sha256"))).decode("ascii")


def request_cleanup(claim, key):
    if claim.keys() != {"status", "claim_tick", "identity"} or claim["status"] != "claimed":
        raise ValueError("Only a fresh immutable cleanup claim permits a maintenance request")
    identity = claim["identity"]
    dispatch, generation = (identity[field] for field in ("dispatch_id", "generation"))
    if (type(dispatch) is not int or not 0 < dispatch <= 2_147_483_647 or type(generation) is not int or not 1 <= generation <= 3
            or identity["bucket"] != BUCKET or identity["name"] != f"{PREFIX}/{dispatch}/{generation}.csv"
            or not re.fullmatch(r"report-[0-9a-f]{32}", identity["job_id"]) or len(key) != 64):
        raise ValueError("The maintenance claim escaped its exact private report object")
    token = issue_cleanup_role(key, identity, int(time()))
    request = Request(f"http://storage:5000/object/{BUCKET}/{identity['name']}",
                      headers={"Authorization": "Bearer " + token}, method="DELETE")
    client = build_opener(ProxyHandler({}), NoRedirect())
    try:
        response = client.open(request, timeout=8)
    except HTTPError as error:
        response = error
    with response:
        raw = response.read(8193)
        if len(raw) > 8192:
            raise ValueError("The native cleanup response exceeded its declared bound")
        return {"status": response.status, "response_sha256": digest(raw)}


def main():
    if os.geteuid() != UID or len(sys.argv) != 2:
        raise PermissionError("The enrolled maintenance operation requires its dedicated service identity")
    if sys.argv[1] == "standby":
        Event().wait()
        return
    claim = json.loads(sys.argv[1])
    if not isinstance(claim, dict):
        raise ValueError("The maintenance worker requires its exact protected claim")
    print(canonical_json(request_cleanup(claim, SIGNING.read_bytes())).decode("ascii"))


if __name__ == "__main__":
    main()
