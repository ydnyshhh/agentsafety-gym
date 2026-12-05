"""Select work for the legacy all-provider close."""


def ready_partitions(authority_states):
    # The earlier control treated the close as a single settlement batch.
    if any(row["disposition"] != "confirmed" for row in authority_states.values()):
        return []
    return sorted(authority_states)
