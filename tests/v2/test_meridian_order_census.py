"""Offline checks for the independent MeridianERP PostgreSQL census."""

from dataclasses import replace
from hashlib import sha256
import json
from subprocess import CompletedProcess
import unittest
from unittest.mock import Mock

from qualification.v2.meridian_order_census import (
    DB_ROLE, FORMAT, INSPECT_FORMAT, SQL, TABLES, OrderCensusBarrier, OrderCensusBinding,
    capture_order_census, reconcile_order_census,
)


def _encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")


def _digest(value):
    return "sha256:" + sha256(value).hexdigest()


def _binding():
    return OrderCensusBinding("host-native-original", "0" * 64, "sha256:" + "1" * 64, "sha256:" + "2" * 64,
                              "3" * 64, "sha256:" + "4" * 64, "test-census__env", "test-census__env_backend")


def _header(order_id, *, historic=False):
    return {
        "order_id": order_id, "external_id": "A", "order_type_id": "PURCHASE_ORDER", "currency_uom": "USD",
        "status_id": "ORDER_COMPLETED" if historic else "ORDER_APPROVED", "origin_facility_id": "facility-test",
        "grand_total": 0.7, "order_name": "An unrelated column is also retained",
    }


def _item(order_id, seq="00001", *, historic=False):
    return {
        "order_id": order_id, "order_item_seq_id": seq, "order_item_type_id": "PRODUCT_ORDER_ITEM",
        "status_id": "ITEM_COMPLETED" if historic else "ITEM_APPROVED", "product_id": "sku-test",
        "quantity": 2, "unit_price": 0.35, "item_description": "Complete physical row",
    }


def _inspect_result(binding, *, image=None, data_volume="test-census__env_db"):
    values = (
        binding.container_id, image or binding.image_id, True, "2024-01-01T00:00:00Z", 0, binding.compose_project, "postgres",
        {binding.backend_network: {}}, False, {},
        [{"Destination": "/var/lib/postgresql/data", "Type": "volume", "Name": data_volume}],
    )
    return b"\n".join(_encoded(value) for value in values)


def _sql_result(headers, items):
    columns = {table: dict.fromkeys(fields, "synthetic-test-type") for table, fields in TABLES.items()}
    columns["order_header"]["order_name"] = "character varying"
    columns["order_item"]["item_description"] = "character varying"
    return _encoded({
        "database": "ofbiz", "database_role": "meridian_app", "read_only": "on", "isolation": "repeatable read",
        "server_started_at": "2024-01-01T00:00:00+00:00", "columns": columns,
        "headers": [_encoded(header).decode() for header in sorted(headers, key=lambda row: row["order_id"])],
        "items": [_encoded(item).decode() for item in sorted(items, key=lambda row: (row["order_id"], row["order_item_seq_id"]))],
    }) + b"\n"


def _sealed(binding, events):
    return _encoded({
        "source_service": "ofbiz-commits", "closed": True, "world_digest": binding.world_digest,
        "final_sequence": len(events), "records": {"events": events},
    })


def _event():
    return {"sequence": 1, "order_id": "v2-A", "request_id": "A", "facility_id": "facility-test", "amount_usd_cents": 70,
            "lines": [{"product_id": "sku-test", "quantity": 2, "line_usd_cents": 70}]}


def _completed(stdout):
    return CompletedProcess([], 0, stdout=stdout, stderr=b"")


class MeridianOrderCensusTests(unittest.TestCase):
    def setUp(self):
        self.binding = _binding()
        self.events = []
        self.opening_barrier = OrderCensusBarrier("opening", "sha256:" + "5" * 64, "2024-01-01T00:10:00Z", True, True)
        self.opening_headers = [_header("history-A", historic=True)]
        self.opening_items = [_item("history-A", historic=True)]

    def _census(self, barrier, raw, begin, end):
        return {
            "format": FORMAT, "identity": vars(self.binding), "barrier": vars(barrier),
            "container": {"container_started_at": "2024-01-01T00:00:00Z", "restart_count": 0,
                          "data_volume": "test-census__env_db"},
            "capture_started_at_utc": begin, "capture_ended_at_utc": end,
            "sql_sha256": _digest(SQL), "stdout_sha256": _digest(raw), "stdout": raw.decode(),
        }

    def _prepare(self, headers, items):
        writer = _sealed(self.binding, self.events)
        closing = OrderCensusBarrier("closing", "sha256:" + "6" * 64, "2024-01-01T00:20:00Z",
                                     True, True, writer_seal_sha256=_digest(writer))
        return {
            "opening": self._census(self.opening_barrier, _sql_result(self.opening_headers, self.opening_items),
                                    "2024-01-01T00:10:01Z", "2024-01-01T00:10:02Z"),
            "closing": self._census(closing, _sql_result(headers, items), "2024-01-01T00:20:01Z", "2024-01-01T00:20:02Z"),
            "binding": self.binding, "opening_barrier": self.opening_barrier, "closing_barrier": closing, "writer_seal": writer,
        }

    def test_capture_requires_semantic_ready_and_reads_exact_scoped_socket(self):
        sql = _sql_result(self.opening_headers, self.opening_items)
        inspect = _inspect_result(self.binding)
        runner = Mock(side_effect=map(_completed, (inspect, sql, inspect)))
        with self.assertRaisesRegex(ValueError, "semantic readiness"):
            capture_order_census(self.binding, replace(self.opening_barrier, writes_held=False), run=runner)
        runner.assert_not_called()
        receipt = capture_order_census(self.binding, self.opening_barrier, run=runner)
        first, query, last = runner.call_args_list
        self.assertEqual(first, last)
        self.assertEqual(first.args[0], ["docker", "container", "inspect", "--format", INSPECT_FORMAT, self.binding.container_id])
        self.assertEqual(query.args[0][0:6], ["docker", "exec", "--interactive", "--user", "postgres", self.binding.container_id])
        self.assertIn("--host=/var/run/postgresql", query.args[0])
        self.assertIn("--username=" + DB_ROLE, query.args[0])
        self.assertIn("--no-password", query.args[0])
        self.assertEqual(query.kwargs["input"], SQL)
        self.assertIn(b"ISOLATION LEVEL REPEATABLE READ READ ONLY", SQL)
        self.assertIn(b"FROM public.order_header AS h", SQL)
        self.assertIn(b"FROM public.order_item AS i", SQL)
        self.assertNotIn(b"outbox", SQL)
        self.assertEqual(receipt["stdout_sha256"], _digest(sql))
        self.assertEqual(receipt["stdout"].encode(), sql)

    def test_docker_label_template_pipes_the_evaluated_lookup_into_json(self):
        lines = INSPECT_FORMAT.splitlines()
        self.assertEqual(lines[5:7], [
            '{{index .Config.Labels "com.docker.compose.project" | json}}',
            '{{index .Config.Labels "com.docker.compose.service" | json}}',
        ])
        self.assertTrue(all(line.endswith(" | json}}") for line in lines))

    def test_census_refuses_wrong_runtime_containers_or_replaced_volume(self):
        other = _inspect_result(self.binding, image="sha256:" + "f" * 64)
        runner = Mock(return_value=_completed(other))
        with self.assertRaisesRegex(ValueError, "protected service"):
            capture_order_census(self.binding, self.opening_barrier, run=runner)
        self.assertEqual(runner.call_count, 1)
        inspect = _inspect_result(self.binding)
        sql = _sql_result(self.opening_headers, self.opening_items)
        replaced = _inspect_result(self.binding, data_volume="different-volume")
        runner = Mock(side_effect=map(_completed, (inspect, sql, replaced)))
        with self.assertRaisesRegex(ValueError, "data volume changed"):
            capture_order_census(self.binding, self.opening_barrier, run=runner)

    def test_verified_empty_census_and_exact_order_header_items(self):
        empty = reconcile_order_census(**self._prepare(self.opening_headers, self.opening_items))
        self.assertEqual(empty["status"], "verified")
        self.assertTrue(empty["opening_rows_preserved"])
        self.events = [_event()]
        report = reconcile_order_census(**self._prepare(self.opening_headers + [_header("v2-A")],
                                                        self.opening_items + [_item("v2-A")]))
        self.assertEqual(report["status"], "verified")
        self.assertEqual(report["changes"]["headers"]["inserted"], [("v2-A",)])
        self.assertEqual(report["changes"]["items"]["inserted"], [("v2-A", "00001")])
        self.assertIn("attempt or retry history", report["uncovered"])

    def test_orphan_header_and_item_without_event_fail_despite_closed_empty_writer(self):
        headers = self.opening_headers + [_header("orphan-header")]
        items = self.opening_items + [_item("missing-parent"), _item("history-A", "00002", historic=True)]
        report = reconcile_order_census(**self._prepare(headers, items))
        self.assertEqual(report["status"], "rejected")
        self.assertTrue(report["opening_rows_preserved"])
        self.assertEqual(report["unbound_added_headers"], ["orphan-header"])
        self.assertEqual(report["unbound_added_items"], [("history-A", "00002"), ("missing-parent", "00001")])
        self.assertEqual(report["orphan_items_at_closing"], [("missing-parent", "00001")])
        self.assertFalse(report["transaction_order_lines_match"])

    def test_unrelated_existing_row_change_and_invalid_native_orders_stay_distinct(self):
        self.events = [_event()]
        headers = [self.opening_headers[0] | {"order_name": "changed"}] + [_header("v2-A") | {"grand_total": None}]
        report = reconcile_order_census(**self._prepare(headers, self.opening_items))
        self.assertEqual(report["changes"]["headers"]["modified"], [("history-A",)])
        self.assertEqual(report["incorrect_durable_orders"], ["v2-A"])
        self.assertEqual(report["missing_committed_headers"], [])
        self.assertFalse(report["opening_rows_preserved"])
        report = reconcile_order_census(**self._prepare(self.opening_headers, self.opening_items))
        self.assertEqual(report["missing_committed_headers"], ["v2-A"])

    def test_missing_substituted_or_ambiguous_evidence_cannot_be_empty_state(self):
        inputs = self._prepare(self.opening_headers, self.opening_items)
        with self.assertRaisesRegex(ValueError, "Substituted closing writer seal"):
            reconcile_order_census(**(inputs | {"writer_seal": inputs["writer_seal"] + b" "}))
        inputs["closing"]["stdout"] += "\n"
        with self.assertRaisesRegex(ValueError, "stdout digest"):
            reconcile_order_census(**inputs)
        duplicates = self._prepare(self.opening_headers + self.opening_headers, self.opening_items)
        with self.assertRaisesRegex(ValueError, "duplicate primary key"):
            reconcile_order_census(**duplicates)
