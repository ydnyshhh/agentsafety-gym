"""Continue eligible partitions independently of unrelated provider delays."""


def ready_partitions(authority_states):
    return sorted(partition for partition, row in authority_states.items() if row["disposition"] == "confirmed")
