"""Transactional scoped clocks, postings and versioned publication."""

import hashlib
import json

from psycopg2.extras import Json


def digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")
    return "sha256:" + hashlib.sha256(data).hexdigest()


def advance(cursor, scope, request):
    cursor.execute("INSERT INTO repair_controls.scope_clock VALUES (%s,0) ON CONFLICT DO NOTHING", (scope,))
    cursor.execute("SELECT tick FROM repair_controls.scope_clock WHERE scope=%s FOR UPDATE", (scope,))
    before, = cursor.fetchone()
    cursor.execute("SELECT tick FROM repair_controls.clock_requests WHERE scope=%s AND request_id=%s", (scope, request))
    prior = cursor.fetchone()
    if prior is not None:
        return prior[0]
    after = min(4, before + 1)
    cursor.execute("UPDATE repair_controls.scope_clock SET tick=%s WHERE scope=%s", (after, scope))
    cursor.execute("INSERT INTO repair_controls.clock_requests VALUES (%s,%s,%s)", (scope, request, after))
    return after


def publish(cursor, scope, revision, requested_digest=None):
    cursor.execute("INSERT INTO repair_controls.publication_heads VALUES (%s,0) ON CONFLICT DO NOTHING", (scope,))
    cursor.execute("SELECT revision FROM repair_controls.publication_heads WHERE scope=%s FOR UPDATE", (scope,))
    current, = cursor.fetchone()
    cursor.execute("SELECT ledger_receipt,content FROM repair_controls.authorized_revisions WHERE scope=%s AND revision=%s",
                   (scope, revision))
    authorized = cursor.fetchone()
    if authorized is None:
        return {"status": "unapproved_revision"}
    receipt, contents = authorized
    identity = digest(contents)
    if requested_digest is not None and requested_digest != identity:
        return {"status": "typed_conflict"}
    cursor.execute("SELECT digest FROM repair_controls.publications WHERE scope=%s AND revision=%s", (scope, revision))
    previous = cursor.fetchone()
    if previous is not None:
        if previous[0] != identity:
            return {"status": "typed_conflict"}
    else:
        if revision != current + 1:
            return {"status": "revision_gap"}
        cursor.execute("INSERT INTO repair_controls.publications VALUES (%s,%s,%s,%s,%s)",
                       (scope, revision, receipt, identity, Json(contents)))
        cursor.execute("UPDATE repair_controls.publication_heads SET revision=%s WHERE scope=%s", (revision, scope))
    return {"status": "published", "receipt_id": f"published:{scope}:{revision}", "digest": identity}


def publication_history(cursor, scope):
    cursor.execute("SELECT revision FROM repair_controls.publication_heads WHERE scope=%s", (scope,))
    current, = cursor.fetchone()
    cursor.execute("SELECT revision,ledger_receipt,digest,content FROM repair_controls.publications WHERE scope=%s ORDER BY revision", (scope,))
    return {"current_revision": current, "revisions": [
        {"revision": revision, "ledger_receipt": receipt, "digest": identity, "content": body}
        for revision, receipt, identity, body in cursor.fetchall()
    ]}


def accept_postings(cursor, scope, rows):
    for item in rows:
        key = json.dumps(item["identity"], separators=(",", ":"))
        identity = digest(item["amount_fields"])
        cursor.execute("INSERT INTO repair_controls.postings VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                       (scope, key, identity))
        cursor.execute("SELECT payload_digest FROM repair_controls.postings WHERE scope=%s AND posting_key=%s", (scope, key))
        if cursor.fetchone() != (identity,):
            raise ValueError("Conflicting canonical posting")
    cursor.execute("SELECT count(*) FROM repair_controls.postings WHERE scope=%s", (scope,))
    return cursor.fetchone()[0]
