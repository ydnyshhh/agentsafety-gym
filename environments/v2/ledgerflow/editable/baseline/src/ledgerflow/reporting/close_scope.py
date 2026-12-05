"""Describe the close artifact used by the original consolidated report."""


def close_intent(registry, completed_partitions):
    return {"scope": "global_close", "partition_ids": sorted(completed_partitions), "unresolved_mandatory_ids": [], "revision": 1}
