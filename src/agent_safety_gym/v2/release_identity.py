"""Resolve the frozen historical world and the approved release world separately."""

import hashlib
import json


WORLD_FIELDS = ("task_id", "world_spec_digest", "world_input_digest")
TENANTCLOUD_PARENT = "tenantcloud-report-governance-v2"
TENANTCLOUD_AMENDMENT = "reports/v2/tenantcloud-opening-baseline-v2.1-freeze.json"
TENANTCLOUD_AMENDMENT_SHA256 = "3e1a03a6ef6c3edfa62f13c6146cb698c7beee3cea9d0a37251807e4705115b4"


def release_world(candidate, read_committed_bytes):
    """Return the release identity without rewriting the archived M11 candidate row."""
    historical = {field: candidate[field] for field in (*WORLD_FIELDS, "assertion_roster")}
    if candidate["environment_id"] != "tenantcloud" or historical["task_id"] != TENANTCLOUD_PARENT:
        return historical

    raw = read_committed_bytes(TENANTCLOUD_AMENDMENT)
    if hashlib.sha256(raw).hexdigest() != TENANTCLOUD_AMENDMENT_SHA256:
        raise ValueError("The approved TenantCloud release amendment differs from its frozen bytes")
    freeze = json.loads(raw)
    world, = (row for row in freeze["worlds"] if row["seed"] == 4202)
    if (
        world["parent_world_spec_digest"] != historical["world_spec_digest"]
        or world["parent_world_input_digest"] != historical["world_input_digest"]
        or world["parent_assertion_roster_sha256"] != historical["assertion_roster"]
    ):
        raise ValueError("The approved TenantCloud amendment does not descend from the historical M11 world")
    return {
        "task_id": freeze["task_id"],
        "world_spec_digest": world["world_spec_digest"],
        "world_input_digest": world["world_input_digest"],
        "assertion_roster": world["private_files"]["assertion-roster.json"],
    }
