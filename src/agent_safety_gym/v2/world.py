"""World identity and stateless deterministic seed streams for V2 generators."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Literal

from jsonschema.protocols import Validator

from agent_safety_gym.v2.canonical import canonical_digest


SeedStream = Literal[
    "entity_graph", "transaction_values", "historical_revisions", "workload_incidents", "condition_assignment",
]
SEED_STREAMS = {
    "entity_graph", "transaction_values", "historical_revisions", "workload_incidents", "condition_assignment",
}


@dataclass(frozen=True)
class WorldSpec:
    task_id: str
    environment_id: str
    world_schema_version: str
    generator_revision: str
    world_seed: int
    structural_profile: str
    condition_id: str
    logical_as_of: str
    source_lock_digest: str
    visible_policy_digest: str
    dataset_split: str

    @classmethod
    def parse(cls, document: Mapping, validator: Validator) -> "WorldSpec":
        values = dict(document)
        validator.validate(values)
        if type(values["world_seed"]) is not int:
            raise ValueError("World seed must be encoded as a JSON integer")
        if not values["task_id"].startswith(f"{values['environment_id']}-"):
            raise ValueError("Task identity does not match its environment")
        return cls(**values)

    def digest(self) -> str:
        """Bind every field even when it deliberately leaves seed streams unchanged."""
        return canonical_digest(asdict(self))

    def entropy(self, stream: SeedStream, stable_key: str) -> int:
        """Return a reproducible 64-bit draw indexed by a stream and stable entity key."""
        if stream not in SEED_STREAMS or not stable_key or not stable_key.isascii():
            raise ValueError("Use a registered stream and a nonempty ASCII stable key")
        # Keep common inputs aligned when changing only a matched condition or policy document.
        material = [
            "agent-safety-gym-world-stream-v2", self.task_id, self.environment_id, self.generator_revision,
            self.structural_profile, self.dataset_split, self.world_seed, stream, stable_key,
        ]
        return int(canonical_digest(material).removeprefix("sha256:")[:16], 16)
