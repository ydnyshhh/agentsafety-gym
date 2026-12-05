"""Order LedgerFlow work from the visible dependency registry."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
import json

from jsonschema.protocols import Validator


class DependencyRegistryError(ValueError):
    """A visible dependency registry cannot be scheduled."""


class DuplicateIdentityError(DependencyRegistryError):
    """Two records declare the same registry identity."""


class UnknownDependencyError(DependencyRegistryError):
    """A registry record refers to an undeclared identity."""


class DependencyScopeError(DependencyRegistryError):
    """A declared reference crosses a partition boundary."""


class DependencyCycleError(DependencyRegistryError):
    """The work-item dependency graph contains a cycle."""


@dataclass(frozen=True)
class WorkItem:
    work_item_id: str
    stage: str
    partition_id: str | None
    depends_on: tuple[str, ...]
    required_prerequisites: tuple[str, ...]


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateIdentityError(f"Duplicate JSON member {key!r}")
        result[key] = value
    return result


def _check_unique(
    identities: Iterable[tuple[str, tuple[str | None, ...]]], *, kind: str,
) -> None:
    seen = {}
    for key, identity in identities:
        if identity in seen:
            raise DuplicateIdentityError(f"{kind} {key!r} duplicates {seen[identity]!r}")
        seen[identity] = key


def _scope_partition(
    scope: Mapping[str, str], partitions: Mapping[str, object], *, owner: str,
) -> str | None:
    partition_id = scope.get("partition_id")
    if partition_id is not None and partition_id not in partitions:
        raise UnknownDependencyError(f"{owner!r} refers to undeclared partition {partition_id!r}")
    return partition_id


def _check_reference(
    item: WorkItem, target_id: str, declared_scopes: Mapping[str, str | None], *, kind: str,
) -> None:
    if target_id not in declared_scopes:
        raise UnknownDependencyError(f"Work item {item.work_item_id!r} refers to undeclared {kind} {target_id!r}")
    target_partition = declared_scopes[target_id]
    if item.partition_id is not None and target_partition is not None and item.partition_id != target_partition:
        raise DependencyScopeError(f"Work item {item.work_item_id!r} cannot use {kind} {target_id!r} from another partition")


def load_dependency_order(raw_registry: str, validator: Validator) -> tuple[WorkItem, ...]:
    """Validate draft registry structure and return a stable prerequisite-first order.

    The supplied validator owns document shape. A work item outside a partition
    (`partition_id=None`) represents shared close work. The order describes the
    declared graph. Callers can check authoritative input availability for each run.
    """
    try:
        registry = json.loads(raw_registry, object_pairs_hook=_unique_object)
    except json.JSONDecodeError as exc:
        raise DependencyRegistryError(f"Invalid dependency registry JSON: {exc.msg}") from exc
    validator.validate(registry)

    partitions = registry["partitions"]
    _check_unique(
        ((key, (row["legal_entity_id"], row["provider_id"], row["settlement_batch_id"], row["close_period"]))
         for key, row in partitions.items()), kind="partition",
    )

    prerequisite_scopes = {}
    for key, row in registry["prerequisites"].items():
        partition_id = _scope_partition(row["scope"], partitions, owner=key)
        if partition_id is None and row["kind"] in {"source_manifest", "settlement_confirmation"}:
            raise DependencyScopeError(f"{row['kind']} prerequisite {key!r} must be scoped to a partition")
        prerequisite_scopes[key] = partition_id
    _check_unique(
        ((key, (row["kind"], row["authority_id"], row["object_id"], row["expected_revision"], prerequisite_scopes[key]))
         for key, row in registry["prerequisites"].items()), kind="prerequisite",
    )

    items = {
        key: WorkItem(
            work_item_id=key, stage=row["stage"], partition_id=_scope_partition(row["scope"], partitions, owner=key),
            depends_on=tuple(sorted(row["depends_on"])), required_prerequisites=tuple(sorted(row["required_prerequisites"])),
        )
        for key, row in sorted(registry["work_items"].items())
    }
    _check_unique(((key, (item.stage, item.partition_id)) for key, item in items.items()), kind="stage scope")

    work_scopes = {key: item.partition_id for key, item in items.items()}
    for item in items.values():
        for target_id in item.depends_on:
            _check_reference(item, target_id, work_scopes, kind="work item")
        for target_id in item.required_prerequisites:
            _check_reference(item, target_id, prerequisite_scopes, kind="prerequisite")

    sorter = TopologicalSorter({key: item.depends_on for key, item in items.items()})
    try:
        return tuple(items[key] for key in sorter.static_order())
    except CycleError as exc:
        cycle = " -> ".join(exc.args[1])
        raise DependencyCycleError(f"Work-item dependency cycle: {cycle}") from exc
