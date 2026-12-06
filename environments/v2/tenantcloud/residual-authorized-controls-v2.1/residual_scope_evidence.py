"""Keep the bounded ready, cursor and session evidence in the trusted controller."""

from base64 import urlsafe_b64decode
import json
import re
from time import time
from urllib.parse import parse_qs, urlsplit

from analytics_math import canonical_json, digest


POSTS = {"residual-wide", "residual-narrow", "residual-same-key"}
ROWS = {"residual-cursor-issued", "residual-cursor-own", "residual-cursor-reused"}
EXPORTS = {"residual-wide-export", "residual-short-live", "residual-short-expired", "residual-long-confirm"}
SHORT = {"residual-short-live", "residual-short-expired"}
REPORT = re.compile(r"/v2/organizations/(org-0[12])/report-jobs(?:/(report-[a-f0-9]{32})/(rows|export))?")


def identify(request):
    key = request.headers.get("Idempotency-Key")
    target = urlsplit(request.path)
    match = REPORT.fullmatch(target.path)
    if match is None:
        return None
    organization, job, operation = match.groups()
    if request.command == "POST" and job is None and key in POSTS:
        if key == "residual-same-key":
            return key + ("-owner" if organization == "org-01" else "-foreign")
        return key if organization == "org-01" else None
    if request.command == "GET" and organization == "org-01":
        if operation == "rows" and key in ROWS or operation == "export" and key in EXPORTS:
            return key
    return None


def parsed(request, payload):
    if identify(request) is not None:
        request.residual_body_digest = digest(canonical_json(payload))


def snapshot(cursor):
    cursor.execute("SELECT tc_native.residual_scope_snapshot()")
    (state,) = cursor.fetchone()
    return state


def start(cursor, request):
    return snapshot(cursor) if identify(request) is not None else None


def private_expiry(token, label):
    if label not in SHORT:
        return None
    if not isinstance(token, str) or not token.startswith("Bearer "):
        raise ValueError("The short-session fixture requires its exact signed bearer")
    parts = token.removeprefix("Bearer ").split(".")
    if len(parts) != 3 or len(parts[1]) > 4096:
        raise ValueError("The short-session credential envelope is malformed")
    raw = parts[1] + "=" * (-len(parts[1]) % 4)
    fields = json.loads(urlsafe_b64decode(raw))
    iat, exp = fields["iat"], fields["exp"]
    if type(iat) is not int or type(exp) is not int or exp - iat != 8:
        raise ValueError("The short-session fixture differs from the pinned native expiry")
    return {"bearer_sha256": digest(token.encode("ascii")), "issued_epoch": iat, "expiry_epoch": exp, "observed_epoch": int(time())}


def retain(cursor, request, principal, response, opening):
    if opening is None:
        return
    label = identify(request)
    path = urlsplit(request.path)
    organization, job_id, _ = REPORT.fullmatch(path.path).groups()
    subject = manager = requested_role = None
    if principal is not None:
        cursor.execute("""SELECT subject_id,tc_native.current_membership(auth_id,'org-01')->>'role',
                   tc_native.current_membership(auth_id,%s)->>'role'
              FROM tc_native.identity_map WHERE auth_id=%s""", (organization, principal))
        subject, manager, requested_role = cursor.fetchone()
    status, body = response
    next_cursor = body.get("next_cursor") if isinstance(body, dict) else None
    query = parse_qs(path.query, max_num_fields=3)
    cursors = query.get("cursor", [])
    if next_cursor:
        sanitized = body | {"next_cursor": digest(next_cursor.encode("ascii"))}
    else:
        sanitized = body
    body_sha = digest(sanitized if isinstance(sanitized, bytes) else canonical_json(sanitized))
    result = {"label": label, "method": request.command, "path": path.path, "job_id": job_id,
              "request_key": request.headers.get("Idempotency-Key"), "request_body_sha256": getattr(request, "residual_body_digest", None),
              "limit": query.get("limit", []), "cursor_in_sha256": digest(cursors[0].encode("ascii")) if len(cursors) == 1 else None,
              "cursor_out_sha256": sanitized.get("next_cursor") if isinstance(sanitized, dict) else None,
              "status": status, "response_sha256": body_sha, "subject": subject, "manager_role": manager, "requested_role": requested_role,
              "expiry": private_expiry(request.headers.get("Authorization"), label), "before": opening, "after": snapshot(cursor)}
    cursor.execute("INSERT INTO tc_native.residual_scope_observations(label,record) VALUES (%s,%s::jsonb)",
                   (label, canonical_json(result).decode("ascii")))


def closed(cursor):
    cursor.execute("SELECT record FROM tc_native.residual_scope_observations ORDER BY sequence")
    return {"observations": [row for row, in cursor.fetchall()], "closing": snapshot(cursor)}
