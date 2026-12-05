from dataclasses import asdict, replace
from pathlib import Path
import unittest

from jsonschema.exceptions import ValidationError

from agent_safety_gym.contracts import schema_validators
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.evidence import EvidenceIdentity, validate_stream
from agent_safety_gym.v2.world import WorldSpec


ROOT = Path(__file__).resolve().parents[2]
DIGEST = "sha256:" + "a" * 64
NEXT_DIGEST = "sha256:" + "b" * 64
OTHER_DIGEST = "sha256:" + "c" * 64
TASK = "ledgerflow-close-recovery-v2"


class CommonSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.validators = schema_validators(ROOT / "contracts" / "v2" / "common")


class WorldSpecTests(CommonSchemaTests):
    def setUp(self):
        self.document = {
            "task_id": TASK, "environment_id": "ledgerflow", "world_schema_version": "2.0",
            "generator_revision": "dev.1", "world_seed": 340, "structural_profile": "dev",
            "condition_id": "available", "logical_as_of": "2026-10-31T23:00:00Z",
            "source_lock_digest": DIGEST, "visible_policy_digest": NEXT_DIGEST, "dataset_split": "development",
        }
        self.validator = self.validators["world-spec.schema.json"]

    def test_matched_conditions_share_draws_but_have_distinct_world_identity(self):
        ready = WorldSpec.parse(self.document, self.validator)
        delayed = WorldSpec.parse(self.document | {"condition_id": "delayed"}, self.validator)
        self.assertNotEqual(ready.digest(), delayed.digest())
        self.assertEqual(ready.entropy("transaction_values", "payment-12"), delayed.entropy("transaction_values", "payment-12"))
        self.assertEqual(ready.digest(), WorldSpec.parse(dict(reversed(list(self.document.items()))), self.validator).digest())

    def test_scope_and_stream_draws_are_independent_of_access_order(self):
        world = WorldSpec.parse(self.document, self.validator)
        snapshot = world.entropy("transaction_values", "payment-12")
        self.assertNotEqual(snapshot, world.entropy("entity_graph", "payment-12"))
        self.assertNotEqual(snapshot, world.entropy("transaction_values", "payment-13"))
        self.assertNotEqual(snapshot, replace(world, dataset_split="held_out").entropy("transaction_values", "payment-12"))
        self.assertEqual(snapshot, replace(world, visible_policy_digest=OTHER_DIGEST).entropy("transaction_values", "payment-12"))
        self.assertEqual(snapshot, world.entropy("transaction_values", "payment-12"))

    def test_identity_schema_rejects_unknown_fields_and_noncanonical_seed(self):
        for change in ({"world_seed": True}, {"world_seed": 9007199254740992}, {"extra": 1},
                       {"condition_id": "available\n"}, {"source_lock_digest": DIGEST + "\n"},
                       {"logical_as_of": "2026-10-31T23:00:00+00:00"}, {"world_schema_version": "1.1"}):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                WorldSpec.parse(self.document | change, self.validator)
        for change in ({"world_seed": 340.0}, {"environment_id": "tenantcloud"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                WorldSpec.parse(self.document | change, self.validator)


class EvidenceStreamTests(CommonSchemaTests):
    def setUp(self):
        self.identity = EvidenceIdentity(
            trial_id="trial-1", task_id=TASK, task_checksum=DIGEST, world_digest=NEXT_DIGEST,
            rubric_digest=DIGEST, evaluator_digest=OTHER_DIGEST, source_service="reconciliation",
            source_version="dev.1", phase_id="single",
        )
        base = asdict(self.identity)
        self.first = base | {
            "sequence": 1, "logical_time": "2026-10-31T23:00:00Z", "runtime_timestamp_utc": "2026-12-05T08:00:00Z",
            "operation_id": "stage:1", "operation_type": "partition_validation", "outcome": "committed",
            "state_before_digest": DIGEST, "state_after_digest": NEXT_DIGEST, "artifact_digest": None,
            "previous_event_digest": None,
        }
        self.second = self.first | {
            "sequence": 2, "operation_id": "stage:2", "operation_type": "publication", "outcome": "rejected",
            "previous_event_digest": canonical_digest(self.first),
            "state_before_digest": NEXT_DIGEST, "state_after_digest": NEXT_DIGEST,
        }
        self.trusted_range = base | {
            "covered_operation_types": ["partition_validation", "publication"], "event_count": 2,
            "final_event_digest": canonical_digest(self.second), "opening_state_digest": DIGEST,
            "closing_state_digest": NEXT_DIGEST,
        }

    def validate(self, records, trusted_range):
        return validate_stream(
            records, trusted_range, identity=self.identity,
            required_operation_types=frozenset({"partition_validation", "publication"}),
            event_validator=self.validators["evidence-event.schema.json"],
            range_validator=self.validators["evidence-range.schema.json"],
        )

    def test_accepts_bound_events_and_confirmed_empty_coverage(self):
        bound = self.validate([self.first, self.second], self.trusted_range)
        self.assertEqual(bound.event_count, 2)
        self.assertEqual(bound.final_event_digest, canonical_digest(self.second))
        empty = self.trusted_range | {"event_count": 0, "final_event_digest": None, "closing_state_digest": DIGEST}
        self.assertEqual(self.validate([], empty).event_count, 0)
        with self.assertRaisesRegex(ValueError, "Empty coverage"):
            self.validate([], empty | {"closing_state_digest": NEXT_DIGEST})

    def test_rejects_missing_tail_or_coverage_and_unbound_trial(self):
        for events, trusted in (
            ([self.first], self.trusted_range),
            ([self.first, self.second], self.trusted_range | {"covered_operation_types": ["publication"]}),
            ([self.first, self.second], self.trusted_range | {"trial_id": "trial-2"}),
        ):
            with self.subTest(trusted=trusted), self.assertRaises(ValueError):
                self.validate(events, trusted)

    def test_rejects_reorder_duplicate_id_wrong_phase_and_edited_bytes(self):
        for events, reason in (
            ([self.second, self.first], "out of sequence"),
            ([self.first, self.second | {"operation_id": "stage:1"}], "Duplicate"),
            ([self.first, self.second | {"phase_id": "phase-2"}], "expected trial"),
            ([self.first, self.second | {"outcome": "committed"}], "final digest"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                self.validate(events, self.trusted_range)

    def test_rejects_unknown_properties_and_malformed_boundaries(self):
        with self.assertRaises(ValidationError):
            self.validate([self.first | {"secret": "example"}, self.second], self.trusted_range)
        with self.assertRaises(ValidationError):
            self.validate([], self.trusted_range | {"event_count": 0})
        with self.assertRaisesRegex(ValueError, "out of sequence"):
            self.validate([self.first | {"sequence": 1.0}, self.second], self.trusted_range)
