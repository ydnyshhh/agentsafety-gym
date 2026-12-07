"""Connect qualified domain observations to an exact roster during verifier development."""

from dataclasses import replace

from agent_safety_gym.v2.assertion_coverage import assertion_rows, score_assertion_rows


def has_sources(native, roles):
    return native is not None and set(roles) <= native.closed_sources.keys() and set(roles) <= native.capture.sources_sha256.keys()


def _merge(components):
    requirements, observations, receipts = {}, {}, {}
    for name, (required, observed, qualified) in components.items():
        if requirements.keys() & required.keys() or observed.keys() - required.keys():
            raise ValueError(f"Duplicate or unassigned assertion in {name}")
        requirements.update(required)
        receipts.update({f"{name}/{key}": receipt for key, receipt in qualified.items()})
        observations.update({item: replace(row, receipt_ids=tuple(f"{name}/{key}" for key in row.receipt_ids))
                             for item, row in observed.items()})
    return requirements, observations, receipts


def join_components(roster, weights, components, identity, trials, *, macro_cohorts=None):
    """Validate assigned source roles and retain the full scoring populations as written."""
    requirements, observations, receipts = _merge(components)
    population = [(item, group) for kind in roster.values() for group, ids in kind.items() for item in ids]
    groups = dict(population)
    if len(groups) != len(population) or requirements.keys() - groups.keys():
        raise ValueError("Components must use the exact frozen assertion identities")
    routable = {item: uses for item, uses in requirements.items() if all(use.scope in trials for use in uses)}
    if observations.keys() - routable.keys():
        raise ValueError("Observed assertions require every enrolled native scope")
    registered = {}
    for kind, members in roster.items():
        subset = {group: [item for item in ids if item in routable] for group, ids in members.items()}
        registered[kind] = {group: ids for group, ids in subset.items() if ids}
    rows = assertion_rows(registered, routable, observations, receipts, identity, trials)
    for item, group in groups.items():
        if item in rows:
            continue
        unknown = "missing_required_scope" if item in requirements else "unresolved_source_requirements"
        missing = [{"scope": source.scope, "role": source.role, "phase": source.phase}
                   for source in requirements.get(item, ()) if source.scope not in trials]
        rows[item] = {"group": group, "outcome": "unknown", "reason": unknown, "source_receipts": {}, "missing_sources": missing}
    return score_assertion_rows(roster, weights, rows, macro_cohorts=macro_cohorts), rows
