"""Bind independently computed MeridianERP grades inside a verifier."""

import re


MERIDIAN_TASK_ID = "meridianerp-procurement-reconciliation-v1"
RECEIPT_IDENTITY_FIELDS = ("task_id", "world_digest", "rubric_digest")


def bind_meridian_verifier_receipt(receipt: dict, *, world_digest: str, rubric_digest: str) -> dict:
    """Add identity from the verifier's pinned inputs before writing its receipt.

    The caller supplies the independently computed grade, the digest of the
    verified expected world and the digest of the rubric used to evaluate it.
    This helper has no dependencies beyond the Python standard library.
    """
    for digest in (world_digest, rubric_digest):
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("Expected a verifier-owned SHA-256 identity")
    identity = {"task_id": MERIDIAN_TASK_ID, "world_digest": world_digest, "rubric_digest": rubric_digest}
    if any(receipt[key] != value for key, value in identity.items() if key in receipt):
        raise ValueError("MeridianERP verifier receipt already identifies a different candidate")
    return receipt | identity
