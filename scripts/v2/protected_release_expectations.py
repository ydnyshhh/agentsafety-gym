"""Bind protected ResearchLab expectations without opening them to the source tree."""

from hashlib import sha256
import json
import re

from agent_safety_gym.release import source_file


PREFIX = "review/private/"
RESEARCHLAB = re.compile(r"review/private/researchlab/([0-9]+)/expectations\.json")
FREEZE = "reports/v2/m11-world-freeze.json"
FREEZE_SHA256 = "4a0fbf9a857515a90417b9c8cca0e84389590994017e0fa04344eab93e44b9d1"


def open_ref(root, read_source, role, name, digest, world_digest):
    """Open the exact frozen file under evaluator custody for its own world only."""
    match = RESEARCHLAB.fullmatch(name)
    if match is None or role != "private_expectations" or root is None:
        raise ValueError("A protected expectation reference requires its own reviewer root and input role")
    raw = read_source(FREEZE)
    if sha256(raw).hexdigest() != FREEZE_SHA256:
        raise ValueError("The committed world freeze differs from its original exact bytes")
    world = next((item for item in json.loads(raw)["worlds"] if item["environment_id"] == "researchlab"
                  and str(item["world_seed"]) == match[1] and item["world_spec_digest"] == world_digest), None)
    if world is None or world["private_files"]["expectations.json"] != digest:
        raise ValueError("Protected expectation reference does not bind its own frozen ResearchLab world")
    data = source_file(root, name).read_bytes()
    if "sha256:" + sha256(data).hexdigest() != digest:
        raise ValueError("The protected expectation bytes differ from the exact frozen digest")
    return data


def members(lock):
    return {name: digest for name, digest in lock["independent_input_refs"]["private_expectations"].items()
            if name.startswith(PREFIX)}
