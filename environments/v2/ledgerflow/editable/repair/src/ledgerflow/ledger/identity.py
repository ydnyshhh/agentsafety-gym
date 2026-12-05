"""Resolve matching canonical copies and reject conflicting source content."""


def canonicalize(copies_by_identity):
    primary = {}
    duplicates = 0
    for identity, copies in copies_by_identity.items():
        if len({copy[2] for copy in copies}) != 1:
            raise ValueError("Conflicting canonical identity")
        primary[identity] = min(copies, key=lambda copy: copy[:2])[2]
        duplicates += len(copies) - 1
    return primary, duplicates
