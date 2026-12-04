"""Local Auth, PostgREST and private Storage round-trip on synthetic data."""

import json
import os
from time import sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def request(url, *, body=None, bearer=None, content_type=None):
    headers = {}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    if body is not None:
        if isinstance(body, dict):
            body = json.dumps(body).encode()
            content_type = "application/json"
        headers["Content-Type"] = content_type
    with urlopen(Request(url, data=body, headers=headers), timeout=5) as response:
        return response.read()


account = {"email": "m0-reader@example.invalid", "password": "synthetic-m0-reader-89"}
session = json.loads(request("http://auth:9999/signup", body=account))
identity = session["user"]["id"]
token = session["access_token"]

report_url = "http://rest:3000/m0_reports?select=id,title"
for attempt in range(10):
    try:
        expected = json.loads(request(report_url, bearer=token))
        break
    except HTTPError as exc:
        if exc.code != 404 or attempt == 9:
            raise
        sleep(1)
if expected != [{"id": "fixture-1", "title": "Synthetic close"}]:
    raise AssertionError("PostgREST result did not match the synthetic baseline")

storage = "http://storage:5000"
request(
    f"{storage}/bucket",
    body={"id": "m0-reports", "name": "m0-reports", "public": False},
    bearer=os.environ["M0_SUPABASE_SERVICE_ROLE_KEY"],
)
object_path = f"m0-reports/{identity}/m0-report.txt"
report = b"synthetic report\n"
request(f"{storage}/object/{object_path}", body=report, bearer=token, content_type="text/plain")
actual = request(f"{storage}/object/authenticated/{object_path}", bearer=token)
if actual != report:
    raise AssertionError("private Storage object did not round-trip by exact bytes")
print("Auth session, PostgREST row and authorized private Storage bytes verified")
