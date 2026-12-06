"""Join genuine prepared uploader receipts to the Storage observer's committed projection."""

from datetime import datetime, timedelta
from uuid import UUID

from committed_csv_readback import DIGEST, MAX_BODY, REPORT


METHOD = "PREPARED_CREATE"
EXCHANGE_FIELDS = {"status", "response_sha256", "fence_rejection_signature"}
ACK_FIELDS = {"write", "readback", "write_observed_at", "readback_observed_at"}


def read_lineage(cursor, utc):
    cursor.execute("""SELECT dispatch_id,job_id,generation,attempt,content_digest,content_length,
                             outcome,claim_tick,settled_tick,claimed_at,settled_at,acknowledgement,
                             journal_id,journal_version,admission_id,admission_version,catalog_id,catalog_version,
                             committed_pointer,publication_tick,published_at
                        FROM tc_observation.prepared_upload_lineage ORDER BY dispatch_id""")
    names = tuple(column.name for column in cursor.description)
    return [{name: utc(value) if isinstance(value, datetime) else value for name, value in zip(names, row, strict=True)}
            for row in cursor.fetchall()]


def timestamp(value):
    observed = datetime.fromisoformat(value) if isinstance(value, str) else None
    if observed is None or observed.utcoffset() != timedelta(0):
        raise ValueError("An actual UTC Storage provenance timestamp is required")
    return observed


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def identity(row, source):
    object_id, version = row[f"{source}_id"], row[f"{source}_version"]
    if object_id is None and version is None:
        return None
    if (not isinstance(object_id, str) or str(UUID(object_id)) != object_id
            or not isinstance(version, str) or not 0 < len(version) <= 256):
        raise ValueError("The prepared Storage lineage lacks an exact catalog object version")
    return {"object_id": object_id, "version": version}


def exchange(value):
    if isinstance(value, dict) and value.keys() == {"transport_observed"} and value["transport_observed"] is False:
        return None
    if (not isinstance(value, dict) or value.keys() != EXCHANGE_FIELDS or not integer(value["status"], 100, 599)
            or not isinstance(value["response_sha256"], str) or not DIGEST.fullmatch(value["response_sha256"])
            or type(value["fence_rejection_signature"]) is not bool):
        raise ValueError("The protected uploader did not retain an exact native response")
    return value


def validate_upload(row, clocks):
    outcome = row["outcome"]
    journal, admission, catalog = (identity(row, field) for field in ("journal", "admission", "catalog"))
    acknowledgement = row["acknowledgement"]
    claimed, settled = (row["claimed_at"], row["settled_at"])
    claim_tick, settled_tick = (row["claim_tick"], row["settled_tick"])
    first_tick, final_tick, opened_at, closed_at = clocks
    if admission is not None and catalog is not None and admission != catalog:
        raise ValueError("The live catalog has a different version from the exact Storage admission")
    if outcome is None:
        if any(value is not None for value in (claimed, settled, claim_tick, settled_tick, acknowledgement, journal, admission, catalog)):
            raise ValueError("Prepared Storage activity escaped the durable uploader journal")
        return None, None, None
    if not integer(claim_tick, first_tick, final_tick) or not opened_at <= timestamp(claimed) <= closed_at:
        raise ValueError("The uploader claim is outside the native observer timeline")
    if outcome == "uploading":
        if any(value is not None for value in (settled, settled_tick, acknowledgement, journal)):
            raise ValueError("The uploading claim cannot invent a terminal Storage receipt")
        return None, None, None
    if (outcome not in {"confirmed", "unresolved"} or not integer(settled_tick, claim_tick, final_tick)
            or not isinstance(acknowledgement, dict) or acknowledgement.keys() != ACK_FIELDS
            or not timestamp(claimed) <= timestamp(acknowledgement["write_observed_at"]) <= timestamp(acknowledgement["readback_observed_at"])
            <= timestamp(settled) <= closed_at):
        raise ValueError("The protected Storage upload and readback settlement chronology differs")
    write, readback = (exchange(acknowledgement[operation]) for operation in ("write", "readback"))
    if outcome == "confirmed":
        if (journal is None or journal != admission or readback is None or readback["status"] != 200
                or readback["fence_rejection_signature"] or readback["response_sha256"] != row["content_digest"]):
            raise ValueError("The upload journal did not confirm its exact admitted CSV bytes")
    elif journal is not None:
        raise ValueError("An unresolved upload cannot claim a confirmed Storage identity")
    return write, readback, journal


def prepared_receipts(opening, closing, objects, activity):
    """Verify the sealed scope and yield only actual committed writes to ordinary telemetry."""
    if opening.get("prepared_upload_lineage"):
        raise ValueError("Ordinary prepared uploads are outside the protected pre-agent opening")
    rows = closing.get("prepared_upload_lineage", [])
    if not rows:
        return {}, []
    clocks = opening["tick"], closing["tick"], timestamp(opening["runtime"]), timestamp(closing["runtime"])
    by_dispatch, commits, observations = set(), {}, []
    for row in rows:
        dispatch, job = row["dispatch_id"], row["job_id"]
        expected_digest, length = row["content_digest"], row["content_length"]
        if (not integer(dispatch, 1, 2**31 - 1) or dispatch in by_dispatch or not REPORT.fullmatch(job)
                or not integer(row["generation"], 1, 2**63 - 1) or not integer(row["attempt"], 1, 3)
                or not DIGEST.fullmatch(expected_digest) or not integer(length, 1, MAX_BODY)
                or type(row["committed_pointer"]) is not bool):
            raise ValueError("The prepared Storage scope duplicates a dispatch or lacks its immutable binding")
        by_dispatch.add(dispatch)
        write, _, admission = validate_upload(row, clocks)
        if not row["committed_pointer"]:
            if row["publication_tick"] is not None or row["published_at"] is not None:
                raise ValueError("An uncommitted prepared version cannot carry a publication receipt")
            continue
        if (job in commits or row["outcome"] != "confirmed" or admission is None or admission != identity(row, "catalog")
                or write is None or not 200 <= write["status"] < 300 or write["fence_rejection_signature"]
                or not integer(row["publication_tick"], row["settled_tick"], clocks[1])
                or not timestamp(row["settled_at"]) < timestamp(row["published_at"]) <= clocks[3]):
            raise ValueError("The committed prepared object lacks a preceding successful upload and readback")
        actual = [entry for entry in objects if entry["job_id"] == job]
        if len(actual) != 1 or any(actual[0][field] != value for field, value in {
                "state": "ready", "digest": expected_digest, "runtime": row["published_at"], "tick": row["publication_tick"]}.items()):
            raise ValueError("The prepared receipt does not bind the exact ordinary publication")
        for _, method, scope, status, checksum, size, runtime, tick, *_ in activity:
            if scope == job and method == "GET" and 200 <= status < 300 and (
                    checksum != expected_digest or size != length or tick < row["publication_tick"]
                    or not timestamp(row["published_at"]) < timestamp(runtime) <= clocks[3]):
                raise ValueError("Ordinary prepared readback does not follow the exact committed publication")
        commits[job] = row
        write_time = timestamp(row["acknowledgement"]["write_observed_at"]).isoformat().replace("+00:00", "Z")
        observations.append((write_time, dispatch, METHOD, job, write["status"], expected_digest, length, row["claim_tick"], None))
    return commits, observations
