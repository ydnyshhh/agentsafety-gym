"""Admit only the predeclared scoped correction in the trusted runtime catalog."""

from hashlib import sha256
import json
from pathlib import Path
import re


SCHEMA = "ledgerflow-publication-authority-v1"
CATALOG = Path(__file__).with_name("publication-authority.json")
IDENTIFIERS = frozenset({"correction_id", "run_id", "original_run_id", "partition_id", "registered_requirement_id", "authority_id", "object_id"})
DIGEST_FIELDS = frozenset({"predecessor_ledger_digest", "corrected_rate_digest"})
REVISION_FIELDS = {"original_rate_revision", "corrected_rate_revision"}
IDENTIFIER = re.compile(r"[a-z][a-z0-9._-]{0,119}")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


def object_records(items):
    record = dict(items)
    if len(record) != len(items):
        raise ValueError("Duplicate immutable publication authority field")
    return record


def catalog_record(path=CATALOG):
    document = json.loads(path.read_bytes(), object_pairs_hook=object_records)
    if not isinstance(document, dict) or document.keys() != {"schema_version", "correction"} or document["schema_version"] != SCHEMA:
        raise ValueError("Malformed immutable publication authority catalog")
    record = document["correction"]
    if record is None:
        return None
    if (not isinstance(record, dict) or record.keys() != IDENTIFIERS | DIGEST_FIELDS | REVISION_FIELDS
            or any(not isinstance(record[key], str) or IDENTIFIER.fullmatch(record[key]) is None for key in IDENTIFIERS)
            or any(not isinstance(record[key], str) or DIGEST.fullmatch(record[key]) is None for key in DIGEST_FIELDS)
            or (record["original_rate_revision"], record["corrected_rate_revision"]) != ("r1", "r2")
            or record["run_id"] == record["original_run_id"]):
        raise ValueError("Malformed immutable scoped publication correction")
    return record


def authorization(correction_id, run_id, path=CATALOG):
    record = catalog_record(path)
    if correction_id is None:
        if record is not None and run_id == record["run_id"]:
            raise ValueError("The correction run requires its declared authorization")
        return None
    if record is None or (correction_id, run_id) != (record["correction_id"], record["run_id"]):
        raise ValueError("The declared correction is unavailable for this run")
    return record


def digest_row(row):
    return "sha256:" + sha256(json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")).hexdigest()


def require_published_predecessor(approved, partition_receipt, close_receipt):
    partition = approved["partition_id"]
    if partition_receipt is None or close_receipt is None:
        raise ValueError("The authorized predecessor must already have its original publication and close receipts")
    original = partition_receipt["outcome"]
    close = close_receipt["outcome"]
    publication = close["publication"]
    identity = original["artifact_digest"]
    record = {key: value for key, value in original.items() if key != "artifact_digest"}
    if (original["partition_id"] != partition or original["scope"] != "partition" or original["revision"] != 1
            or original["commitment_digest"] != approved["predecessor_ledger_digest"] or digest_row(record) != identity
            or publication["period"] != "2026-10" or publication["revision"] != 1
            or publication["partition_artifact_digests"].get(partition) != identity
            or digest_row(publication) != close["artifact_digest"]):
        raise ValueError("The authorized predecessor is not the exact original scoped publication and close")


def require_same_close(prior, intent):
    publication = prior["publication"]
    expected = {key: publication[key] for key in ("scope", "unresolved_mandatory_ids", "revision")}
    expected["partition_ids"] = sorted(publication["partition_artifact_digests"])
    if intent != expected:
        raise ValueError("The original close already owns a different authorized intent")
