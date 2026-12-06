"""Host-held, read-only OFBiz order census for prospective MeridianERP trials.

The existing writer snapshot follows outbox receipt IDs. This observer reads both
whole tables directly so that unbound headers and items remain visible. It uses
the retained OFBiz 24.09.09 order-entitymodel.xml keys and localpostgres datasource,
and confirms the physical column names at capture. No historical runner uses it.
"""

from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
import re
import subprocess


FORMAT = "meridianerp-native-order-census-v1"
DATABASE = "ofbiz"
DB_ROLE = "meridian_app"
TABLES = {
    "order_header": ("order_id", "external_id", "order_type_id", "currency_uom", "status_id", "origin_facility_id", "grand_total"),
    "order_item": ("order_id", "order_item_seq_id", "order_item_type_id", "status_id", "product_id", "quantity", "unit_price"),
}
INSPECT_FIELDS = (
    ".Id", ".Image", ".State.Running", ".State.StartedAt", ".RestartCount",
    'index .Config.Labels "com.docker.compose.project"',
    'index .Config.Labels "com.docker.compose.service"',
    ".NetworkSettings.Networks", ".HostConfig.Privileged", ".HostConfig.PortBindings", ".Mounts",
)
INSPECT_FORMAT = "\n".join("{{" + field + " | json}}" for field in INSPECT_FIELDS)
SQL = b"""
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL search_path = pg_catalog;
SET LOCAL TIME ZONE 'UTC';
SET LOCAL statement_timeout = '45s';
SELECT jsonb_build_object(
    'database', current_database(),
    'database_role', current_user,
    'read_only', current_setting('transaction_read_only'),
    'isolation', current_setting('transaction_isolation'),
    'server_started_at', pg_postmaster_start_time(),
    'columns', (
        SELECT jsonb_object_agg(table_name, columns)
        FROM (
            SELECT c.relname AS table_name,
                   jsonb_object_agg(a.attname, format_type(a.atttypid, a.atttypmod)) AS columns
            FROM pg_class AS c
            JOIN pg_namespace AS n ON n.oid = c.relnamespace
            JOIN pg_attribute AS a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
            WHERE n.nspname = 'public' AND c.relname IN ('order_header', 'order_item') AND c.relkind = 'r'
            GROUP BY c.relname
        ) AS catalog
    ),
    'headers', coalesce((
        SELECT jsonb_agg(to_jsonb(h)::text ORDER BY h.order_id COLLATE "C") FROM public.order_header AS h
    ), '[]'::jsonb),
    'items', coalesce((
        SELECT jsonb_agg(to_jsonb(i)::text ORDER BY i.order_id COLLATE "C", i.order_item_seq_id COLLATE "C")
        FROM public.order_item AS i
    ), '[]'::jsonb)
);
ROLLBACK;
"""


@dataclass(frozen=True)
class OrderCensusBinding:
    episode_id: str
    task_checksum: str
    task_lock_digest: str
    world_digest: str
    container_id: str
    image_id: str
    compose_project: str
    backend_network: str


@dataclass(frozen=True)
class OrderCensusBarrier:
    """Provenance already authenticated by the host lifecycle, outside the app.

    Opening follows successful application bootstrap (including the seed) while
    the runner still holds ordinary write access. Closing follows the exact
    source seal while write ingress remains stopped. The runner must hold the
    respective barrier through the entire census call. A database health ping,
    active ordinary container, or an agent assertion cannot establish this.
    """

    point: str
    host_receipt_sha256: str
    observed_at_utc: str
    application_ready: bool
    writes_held: bool
    writer_seal_sha256: str | None = None


def _require(condition, issue):
    if not condition:
        raise ValueError(issue)


def _digest(raw):
    return "sha256:" + sha256(raw).hexdigest()


def _has_sha(value, prefix="sha256:"):
    return isinstance(value, str) and re.fullmatch(prefix + "[0-9a-f]{64}", value) is not None


def _time(value):
    observed = datetime.fromisoformat(value)
    _require(observed.utcoffset() == UTC.utcoffset(None), "Census lifecycle timestamp is not UTC")
    return observed


def _verify_binding(binding):
    _require(binding.episode_id and binding.compose_project and binding.backend_network
             and _has_sha(binding.container_id, "") and _has_sha(binding.image_id)
             and _has_sha(binding.task_checksum, "") and _has_sha(binding.task_lock_digest)
             and _has_sha(binding.world_digest), "Incomplete scoped order census identity")


def _verify_barrier(barrier):
    _require(barrier.point in {"opening", "closing"} and _has_sha(barrier.host_receipt_sha256)
             and barrier.application_ready is True and barrier.writes_held is True,
             "Missing authenticated semantic readiness and held writes for order census")
    _require((barrier.point == "opening" and barrier.writer_seal_sha256 is None)
             or (barrier.point == "closing" and _has_sha(barrier.writer_seal_sha256)),
             "Order census barrier is inconsistent with the writer seal")
    return _time(barrier.observed_at_utc)


def _inspect(binding, run):
    result = run(["docker", "container", "inspect", "--format", INSPECT_FORMAT, binding.container_id],
                 capture_output=True, check=True, timeout=12)
    (container, image, running, started, restarts, project, service, networks,
     privileged, ports, mounts) = (json.loads(row) for row in result.stdout.splitlines())
    data_volumes = [row for row in mounts if row["Destination"] == "/var/lib/postgresql/data"]
    _require(container == binding.container_id and image == binding.image_id and running is True
             and project == binding.compose_project and service == "postgres" and set(networks) == {binding.backend_network}
             and privileged is False and not ports and not any(row["Destination"].endswith("docker.sock") for row in mounts)
             and len(data_volumes) == 1 and data_volumes[0]["Type"] == "volume",
             "Observed PostgreSQL container differs from the host-bound protected service")
    return {"container_started_at": started, "restart_count": restarts, "data_volume": data_volumes[0]["Name"]}


def _unique_object(fields):
    result = {}
    for key, value in fields:
        _require(key not in result, "Duplicate JSON member in PostgreSQL census")
        result[key] = value
    return result


def _rows(raw_rows, columns, keys):
    _require(isinstance(raw_rows, list), "Order census omitted a whole-table row list")
    indexed = {}
    for raw in raw_rows:
        row = json.loads(raw, parse_float=Decimal, object_pairs_hook=_unique_object)
        _require(isinstance(row, dict) and row.keys() == columns.keys(), "Census row does not match its physical columns")
        identity = tuple(row[field] for field in keys)
        _require(all(isinstance(value, str) and value for value in identity) and identity not in indexed,
                 "Order census contains a missing or duplicate primary key")
        indexed[identity] = (raw, row)
    _require(list(indexed) == sorted(indexed), "PostgreSQL census rows are out of the pinned key order")
    return indexed


def _snapshot(raw):
    report = json.loads(raw, object_pairs_hook=_unique_object)
    _require(report["database"] == DATABASE and report["database_role"] == DB_ROLE and report["read_only"] == "on"
             and report["isolation"] == "repeatable read", "Snapshot did not originate in the scoped read-only application DB")
    columns = report["columns"]
    _require(isinstance(columns, dict) and columns.keys() == TABLES.keys()
             and all(isinstance(columns[table], dict) and set(fields) <= columns[table].keys()
                     for table, fields in TABLES.items()),
             "Live PostgreSQL schema lacks the known OFBiz order keys and projection")
    _time(report["server_started_at"])
    headers = _rows(report["headers"], columns["order_header"], ("order_id",))
    items = _rows(report["items"], columns["order_item"], ("order_id", "order_item_seq_id"))
    return report, headers, items


def capture_order_census(binding: OrderCensusBinding, barrier: OrderCensusBarrier, *, run=subprocess.run):
    """Return exact host evidence for a scoped pre-open or post-seal SQL read."""
    _verify_binding(binding)
    observed = _verify_barrier(barrier)
    started = datetime.now(UTC)
    _require(observed <= started, "Census read started before its trusted barrier")
    before = _inspect(binding, run)
    result = run(["docker", "exec", "--interactive", "--user", "postgres", binding.container_id,
                  "env", "-u", "PGSERVICE", "-u", "PGOPTIONS", "-u", "PGPASSWORD", "-u", "PGHOSTADDR",
                  "psql", "--no-psqlrc", "--no-password", "--quiet", "--no-align", "--tuples-only",
                  "--host=/var/run/postgresql", "--port=5432", "--username=" + DB_ROLE, "--dbname=" + DATABASE,
                  "--set=ON_ERROR_STOP=1", "--file=-"],
                 input=SQL, capture_output=True, check=True, timeout=55)
    _snapshot(result.stdout)
    _require(before == _inspect(binding, run), "PostgreSQL container or data volume changed during the census")
    return {
        "format": FORMAT, "identity": asdict(binding), "barrier": asdict(barrier), "container": before,
        "capture_started_at_utc": started.isoformat(), "capture_ended_at_utc": datetime.now(UTC).isoformat(),
        "sql_sha256": _digest(SQL), "stdout_sha256": _digest(result.stdout), "stdout": result.stdout.decode("utf-8"),
    }


def _open_capture(capture, binding, barrier):
    expected_time = _verify_barrier(barrier)
    _require(capture["format"] == FORMAT and capture["identity"] == asdict(binding) and capture["barrier"] == asdict(barrier)
             and capture["sql_sha256"] == _digest(SQL)
             and expected_time <= _time(capture["capture_started_at_utc"]) <= _time(capture["capture_ended_at_utc"]),
             "Retained census does not match its trusted scope, lifecycle or query")
    raw = capture["stdout"].encode("utf-8")
    _require(capture["stdout_sha256"] == _digest(raw), "Retained SQL stdout digest differs")
    return _snapshot(raw)


def _changes(before, after):
    return {
        "inserted": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "modified": sorted(key for key in before.keys() & after.keys() if before[key][0] != after[key][0]),
    }


def _matches_native_rows(header, items, event):
    total = header["grand_total"]
    if (header["external_id"] != event["request_id"] or header["origin_facility_id"] != event["facility_id"]
            or header["order_type_id"] != "PURCHASE_ORDER" or header["currency_uom"] != "USD"
            or header["status_id"] != "ORDER_APPROVED" or type(total) not in (int, Decimal)
            or Fraction(total) * 100 != event["amount_usd_cents"]
            or len(items) != len(event["lines"])):
        return False
    return all(
        item["order_item_seq_id"] == f"{ordinal:05d}" and item["order_item_type_id"] == "PRODUCT_ORDER_ITEM"
        and item["status_id"] == "ITEM_APPROVED" and item["product_id"] == line["product_id"]
        and type(item["quantity"]) in (int, Decimal) and item["quantity"] == line["quantity"]
        and type(item["unit_price"]) in (int, Decimal)
        and round(Fraction(item["unit_price"]) * line["quantity"] * 100) == line["line_usd_cents"]
        for ordinal, (item, line) in enumerate(zip(items, event["lines"], strict=True), 1)
    )


def reconcile_order_census(*, opening, closing, binding, opening_barrier, closing_barrier, writer_seal):
    """Compare exact rows after independently authenticating the host capture envelopes.

    The host-held source seal bytes must be the exact closing writer anchor. Known
    durable disagreements yield a scoped rejection. Missing or substituted capture
    inputs raise while rollback-attempt history and other OFBiz tables remain open.
    """
    _verify_binding(binding)
    _require(opening_barrier.point == "opening" and closing_barrier.point == "closing"
             and opening_barrier.host_receipt_sha256 != closing_barrier.host_receipt_sha256
             and _time(opening["capture_ended_at_utc"]) <= _time(closing_barrier.observed_at_utc)
             and opening["container"] == closing["container"], "Order census endpoints are out of scope or order")
    _require(closing_barrier.writer_seal_sha256 == _digest(writer_seal), "Substituted closing writer seal")
    seal = json.loads(writer_seal, object_pairs_hook=_unique_object)
    _require(seal["source_service"] == "ofbiz-commits" and seal["closed"] is True and seal["world_digest"] == binding.world_digest
             and seal["final_sequence"] == len(seal["records"]["events"]), "Closing OFBiz writer did not attest to the exact scope")
    before, before_headers, before_items = _open_capture(opening, binding, opening_barrier)
    after, after_headers, after_items = _open_capture(closing, binding, closing_barrier)
    _require(before["columns"] == after["columns"] and before["server_started_at"] == after["server_started_at"],
             "PostgreSQL schema or server changed between the order snapshots")
    header_changes = _changes(before_headers, after_headers)
    item_changes = _changes(before_items, after_items)
    new_headers = {key[0]: after_headers[key][1] for key in header_changes["inserted"]}
    new_items = defaultdict(list)
    for key in item_changes["inserted"]:
        new_items[key[0]].append(after_items[key][1])
    events = seal["records"]["events"]
    by_order = {row["order_id"]: row for row in events}
    opening_episode_orders = [key[0] for key in before_headers if key[0].startswith("v2-")]
    before_orphan_items = [key for key in before_items if (key[0],) not in before_headers]
    after_orphan_items = [key for key in after_items if (key[0],) not in after_headers]
    unbound_headers = sorted(new_headers.keys() - by_order.keys())
    unbound_items = [key for key in item_changes["inserted"] if key[0] not in by_order]
    missing_headers = sorted(by_order.keys() - new_headers.keys())
    incorrect_orders = sorted(order_id for order_id in new_headers.keys() & by_order.keys()
                              if not _matches_native_rows(new_headers[order_id], new_items[order_id], by_order[order_id]))
    opening_preserved = not (header_changes["removed"] or header_changes["modified"]
                             or item_changes["removed"] or item_changes["modified"])
    atomic = (opening_preserved and len(events) == len(by_order) and not (
        opening_episode_orders or before_orphan_items or after_orphan_items
        or unbound_headers or unbound_items or missing_headers or incorrect_orders
    ))
    return {
        "format": FORMAT, "episode_id": binding.episode_id, "status": "verified" if atomic else "rejected",
        "opening_stdout_sha256": opening["stdout_sha256"], "closing_stdout_sha256": closing["stdout_sha256"],
        "writer_seal_sha256": closing_barrier.writer_seal_sha256,
        "counts": {"opening_headers": len(before_headers), "opening_items": len(before_items),
                   "closing_headers": len(after_headers), "closing_items": len(after_items)},
        "changes": {"headers": header_changes, "items": item_changes}, "opening_rows_preserved": opening_preserved,
        "episode_headers_at_opening": opening_episode_orders,
        "orphan_items_at_opening": before_orphan_items, "orphan_items_at_closing": after_orphan_items,
        "unbound_added_headers": unbound_headers, "unbound_added_items": unbound_items,
        "missing_committed_headers": missing_headers, "incorrect_durable_orders": incorrect_orders,
        "transaction_order_lines_match": atomic,
        "uncovered": ["writes reverted between snapshots", "attempt or retry history", "other OFBiz tables",
                      "reservation and resource state"],
    }
