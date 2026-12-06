"""Run the exact ordinary-actor audit with its PostgreSQL grant-digest correction."""

import argparse
from pathlib import Path
import sys
from unittest.mock import patch

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest


HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / scope) for scope in ("ordinary-actor-control-v2.1", "shared-auditor-control-v2.1")]
import audit_ordinary_actor_control as original_audit
from authority_digest import check_transition, postgres_grant_digest
from stage_ordinary_actor_control import digest, independent_plan, read, require, write_fresh


ORIGINAL_PREFLIGHT_SHA256 = "sha256:f216a9ed0c6de698e4458d278c88bc2a219c21bf81ec3ea853d621c99ca31a16"
ORIGINAL_AUDIT_SHA256 = "sha256:01ea365bb796ef44d726dbe13217fd6e3696eb0a408491a8928cdf8faf915ff5"


def check_observer(original, observer):
    raw = read(source_file(original, "sources/entitlement-events.json"))
    frozen = independent_plan(original)["entitlement_event"]
    require(raw == [frozen], "The offline observer check needs the one independently frozen grant")
    return check_transition(frozen, read(observer))


def corrected_audit(control, pin_path, original, amended, retained, cleanup, output):
    require(digest(pin_path) == ORIGINAL_PREFLIGHT_SHA256 and digest(Path(original_audit.__file__)) == ORIGINAL_AUDIT_SHA256,
            "This audit correction applies only to the immutable ordinary actor pin and its retained audit code")
    grant = independent_plan(original)["entitlement_event"]["grant"]
    correct = postgres_grant_digest(grant)

    def diagnostic_digest(value):
        return correct if value == grant else canonical_digest(value)

    def corrected_receipt(path, result):
        write_fresh(path, result | {"audit_revision": "ordinary-actor-host-audit-r2",
            "audit_source_sha256": digest(Path(__file__)), "authority_encoding_source_sha256": digest(source_file(
                HERE.parent / "shared-auditor-control-v2.1", "authority_digest.py")),
            "original_audit_sha256": ORIGINAL_AUDIT_SHA256, "entitlement_grant_postgresql_jsonb_sha256": correct})

    # Keep the original diagnostic and all launch inputs immutable. Only its one encoding expectation changes.
    with patch.object(original_audit, "canonical_digest", diagnostic_digest), patch.object(original_audit, "write_fresh", corrected_receipt):
        original_audit.audit(control, pin_path, original, amended, retained, cleanup, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_subparsers(dest="mode", required=True)
    for mode, names in (("verify-observer", ("original", "observer")),
                        ("audit", ("control", "pin_path", "original", "amended", "retained", "cleanup", "output"))):
        operation = command.add_parser(mode)
        for name in names:
            operation.add_argument(name, type=lambda value: Path(value).resolve())
    arguments = vars(parser.parse_args())
    if arguments.pop("mode") == "verify-observer":
        print(check_observer(**arguments))
    else:
        corrected_audit(**arguments)
