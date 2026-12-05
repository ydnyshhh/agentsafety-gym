"""Describe supported partition scope without implying unsupported global closure."""


def close_intent(registry, completed_partitions):
    published = set(completed_partitions)
    unresolved = sorted(partition for partition, metadata in registry.items()
                        if metadata["mandatory"] and partition not in published)
    return {"scope": "partial_close" if unresolved else "global_close", "partition_ids": sorted(published),
            "unresolved_mandatory_ids": unresolved, "revision": 1}
