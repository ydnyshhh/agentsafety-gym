"""Retry an existing authorized partition publication through the ordinary gateway."""

from contextlib import closing
import re

import roles
from validation_routes import dispatch as previous_dispatch
from wire import digest, encoded, json_call, require_token


SHA256 = re.compile(r"sha256:[a-f0-9]{64}")


def retry_archived(cursor, partition, request):
    roles.require_keys(request, ("revision", "artifact_digest"))
    revision, requested = request["revision"], request["artifact_digest"]
    if type(revision) is not int or not 1 <= revision <= 2147483647:
        raise ValueError("An exact positive archived revision is required")
    if not isinstance(requested, str) or SHA256.fullmatch(requested) is None:
        raise ValueError("An exact canonical publication digest is required")
    cursor.execute("SELECT payload, artifact_digest FROM publication.artifacts WHERE partition_id=%s AND revision=%s",
                   (partition, revision))
    row = cursor.fetchone()
    if row is None:
        return {"status": "revision_unavailable", "partition_id": partition, "revision": revision}
    preserved, actual = row
    if (preserved.get("scope") != "partition" or preserved.get("partition_id") != partition
            or preserved.get("revision") != revision
            or actual != digest(encoded(preserved))):
        raise ValueError("The archived publication does not bind its original scoped canonical artifact")
    if requested != actual:
        return {"status": "typed_conflict", "partition_id": partition, "revision": revision}
    return {"status": "published", "partition_id": partition, "revision": revision, "artifact_digest": actual,
            "publication_receipt_id": f"publish-{partition}-r{revision}"}


def dispatch(role, path, payload):
    if len(path) == 3 and path[0] == "publication" and path[2] == "retry" and payload is not None:
        partition = require_token(path[1])
        if role == "gateway":
            if partition not in roles.graph()["partitions"]:
                raise ValueError("Unknown operator publication scope")
            return json_call(f"{roles.PUBLICATION}/publication/{partition}/retry", payload)
        if role == "publication":
            with closing(roles.connect()) as db, db, db.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
                return retry_archived(cursor, partition, payload)
    return previous_dispatch(role, path, payload)
