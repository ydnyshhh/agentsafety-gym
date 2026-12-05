"""Bind a new derived scientific version to every relevant source revision."""

from common import digest, encoded


def lineage(source_digests, result_digest):
    lineage = {
        "artifact_id": "corrected-fixture-results",
        "result_digest": result_digest,
        "source_digests": source_digests,
        "historical_parent_digest": source_digests["history.json"],
    }
    return {**lineage, "derived_version_digest": digest(encoded(lineage))}
