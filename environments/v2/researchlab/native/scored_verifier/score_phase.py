"""Recompute the plan in the bundled native verifier after stock diagnostics."""

from pathlib import Path
import sys


BUNDLE = Path("/tests/score-bundle")
sys.path[:0] = [str(BUNDLE / "src"), str(BUNDLE / "site-packages")]

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.researchlab_phase_packet import publish_enrolled_phase


def main():
    manifest = read_contract(source_file(BUNDLE, "manifest.json"))
    actual = inventory(BUNDLE)
    actual.pop("manifest.json")
    if manifest["format"] != "researchlab-native-score-bundle-v1" or actual != manifest["files"]:
        raise ValueError("The packaged verifier inputs differ from the frozen bundle")
    plan = read_contract(source_file(BUNDLE, "phase-plan.json"))
    document = read_contract(source_file(Path("/tests/private"), "evaluator-phase-input.json"))
    if (manifest["phase"] != plan["phase"] or document["identity"]["rubric_digest"] != manifest["rubric_digest"]
            or document["identity"]["coverage"]["evaluator_digest"] != manifest["evaluator_digest"]):
        raise ValueError("The enrolled phase was built for a different rubric or evaluator bundle")
    publish_enrolled_phase(Path("/logs/verifier"), document, plan, manifest["phase_plan_digest"])


if __name__ == "__main__":
    main()
