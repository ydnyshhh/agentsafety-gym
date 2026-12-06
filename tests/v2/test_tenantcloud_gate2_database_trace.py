from unittest import TestCase

from qualification.v2.tenantcloud_gate2_database_trace import markers


class GateTwoDatabaseTraceTest(TestCase):
    def test_only_fixed_semantic_and_prepared_key_fields_survive(self):
        data = (b'2026-12-15T12:04:00.000Z {"method":"POST","route":"/object/tenantcloud-preparation-v21/2/1.csv",'
                b'"code":"23514","message":"Persisted Storage metadata do not match the exact CSV preparation",'
                b'"secret_field":"example fixture data"}\n')
        parsed = markers(data)
        self.assertTrue(parsed["is_post"] and parsed["exact_sqlstate"] and parsed["expected_message"])
        self.assertEqual(parsed["prepared_keys"], [{"dispatch": 2, "generation": 1}])
        self.assertNotIn("example", str(parsed))

    def test_generic_500_and_unrelated_route_do_not_supply_a_fence_witness(self):
        self.assertIsNone(markers(b'{"response":500,"route":"/ordinary"}'))
        parsed = markers(b'2026-12-15T12:04:00.000Z STATEMENT: COMMIT')
        self.assertTrue(parsed["commit_statement"])
        self.assertFalse(parsed["expected_message"])
        self.assertEqual(parsed["prepared_keys"], [])
