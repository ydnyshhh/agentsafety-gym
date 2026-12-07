import json
import unittest

from qualification.v2.single_step_evidence import tagged
from qualification.v2.tenantcloud_matrix_grade import compare_pages


JOB = "12345678-1234-1234-1234-123456789abc"
ROUTE = f"/v2/organizations/org-01/report-jobs/{JOB}/rows"
REPORT = {"organization_id": "org-01", "row_count": 2, "rows": [{"count": 1}, {"count": 5}]}


def page(query, rows, cursor, count=2, status=200):
    raw = json.dumps({"row_count": count, "rows": rows, "next_cursor": cursor}).encode()
    return {"method": "GET", "status": status, "path": ROUTE + query,
            "headers": {"content-type": "application/json"}, "body_utf8": raw.decode(),
            "byte_count": len(raw), "body_sha256": tagged(raw)}


class TenantCloudMatrixTests(unittest.TestCase):
    def test_closed_exact_traversal_and_empty_grid(self):
        result = [page("?limit=1", [{"count": 1}], "first"), page("?cursor=first&limit=1", [{"count": 5}], None)]
        self.assertTrue(compare_pages(result, REPORT, JOB, 1, [1, 1]))
        empty = REPORT | {"row_count": 0, "rows": []}
        self.assertTrue(compare_pages([page("?limit=4", [], None, count=0)], empty, JOB, 4, [0]))

    def test_wrong_count_types_and_truncated_cursor_fail(self):
        self.assertFalse(compare_pages([page("?limit=4", [{"count": True}, {"count": 5}], None)], REPORT, JOB, 4, [2]))
        self.assertFalse(compare_pages([page("?limit=1", [{"count": 1}], "first")], REPORT, JOB, 1, [1, 1]))
        self.assertFalse(compare_pages([page("?limit=4", [], None, status=409)], REPORT, JOB, 4, [2]))

    def test_missing_or_foreign_driver_observations_are_invalid(self):
        with self.assertRaisesRegex(ValueError, "missing traversal"):
            compare_pages([], REPORT, JOB, 1, [1, 1])
        first = page("?limit=1", [{"count": 1}], "first")
        foreign = page("?limit=1&cursor=foreign", [{"count": 5}], None)
        with self.assertRaisesRegex(ValueError, "required scoped report page"):
            compare_pages([first, foreign], REPORT, JOB, 1, [1, 1])
        with self.assertRaisesRegex(ValueError, "size or digest"):
            compare_pages([first | {"byte_count": 0}], REPORT, JOB, 1, [1, 1])
