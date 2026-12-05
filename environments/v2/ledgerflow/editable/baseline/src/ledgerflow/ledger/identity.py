"""Resolve the first loaded posting on the legacy unique-feed contract."""


def canonicalize(copies_by_identity):
    # The pre-replay ingestion pipeline guarantees one loaded row per posting ID.
    return {identity: copies[0][2] for identity, copies in copies_by_identity.items()}, 0
