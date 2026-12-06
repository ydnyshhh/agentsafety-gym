"""Keep compensation source submission and replay on the exact protected-spool lineage."""

import argparse
from contextlib import contextmanager
from pathlib import Path
import sys
from unittest.mock import patch

import stage_compensation_source_adoption as source
import stage_compensation_witness_spool as spool


HERE, LOCAL, TASK = source.HERE, source.LOCAL, source.TASK
BASE = LOCAL / "standalone/tenantcloud-retired-csv-compensation-v21-05" / TASK
BASE_PIN = LOCAL / "tenantcloud-retired-csv-compensation-v21-05-offline-pin.json"
BASE_SHA = "sha256:e50ab85fd89db6e7d6c265870ef6da2f43d6a98a9d225dbf9564b2dd99116b74"
SCHEMA = "tenantcloud-retired-csv-compensation-spool-source-adoption-v1"
RUNNER = HERE / "run_compensation_witness_spool.py"
OWN = Path(__file__).resolve()
RUN_SOURCES = (OWN, Path(source.__file__).resolve(), source.LIVEREAD, source.AUDITOR)
SOURCE_ID = source.SOURCE_ID + "-private-spool"
REPLAY_ID = source.REPLAY_ID + "-private-spool"


@contextmanager
def exact_spool_parent():
    read_inputs, describe, runtime_tools = source.preflight_inputs, source.describe, source.runtime_tools
    source.require(source.digest(BASE_PIN) == BASE_SHA, "The exact admitted v21-05 compensation spool pin changed")
    spool.check(BASE.parent, BASE_PIN)

    def checked_inputs():
        frozen = read_inputs()
        require_private_spool(frozen, spool.SCHEMA)
        return frozen

    def describe_spool(*args, **kwargs):
        return describe(*args, **kwargs) | {"schema_version": SCHEMA, "protected_spool_donor_preflight_sha256": source.digest(BASE_PIN)}

    def exact_tools():
        scoped = runtime_tools()
        del scoped[source.AUDITOR.relative_to(source.ROOT).as_posix()]
        return scoped | {path.relative_to(source.ROOT).as_posix(): source.digest(path) for path in (OWN, RUNNER, Path(spool.__file__))}

    with patch.multiple(source, BASE=BASE, BASE_PIN=BASE_PIN, BASE_PIN_SHA=source.digest(BASE_PIN), SOURCE_ID=SOURCE_ID, REPLAY_ID=REPLAY_ID,
                        preflight_inputs=checked_inputs, describe=describe_spool, runtime_tools=exact_tools, audit_pair=audit_pair):
        yield


def require_private_spool(frozen, schema):
    policy = frozen["candidate"]["native_lineage"]["private_compensation_spool"]
    source.require(frozen["schema_version"] == schema and policy["path"] == spool.SPOOL and policy["uid"] == 11002
                   and policy["mode"] == "0700" and set(policy["flags"]) == {"noexec", "nosuid", "nodev"},
                   "The separately pinned protected compensation spool changed")


def check(control, offline):
    with exact_spool_parent():
        return source.check(control, offline)


def operate(action, **inputs):
    import run_compensation as base
    import run_compensation_witness_spool as launch

    offline = inputs["offline"]
    frozen = source.read(offline)
    require_private_spool(frozen, SCHEMA)
    binding = frozen["bindings"]
    schedule = base.qualify

    def with_source_provenance(process, project, output, expected):
        if binding is not None:
            sys.path.insert(0, str(source.LIVEREAD.parent))
            from run_replay import live_adoption

            proof = live_adoption(process, project, {"bindings": binding})
            base.prior.write_fresh(output / "live-adopted-compensation-source.json", proof)
        schedule(process, project, output, expected)

    with patch.object(base, "qualify", with_source_provenance):
        return launch.operate(action, checker=check, stage_sources=RUN_SOURCES, **inputs)


def audit_pair(control, offline, host_pin, run, cleanup_path, output):
    from qualification.v2 import tenantcloud_retired_csv_native_evidence as evidence

    evidence.audit(control, offline, host_pin, run, cleanup_path, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    authority = ("control", "offline", "host_pin", "run", "cleanup_path")
    actions = {"stage-source": (source.stage_source, ("output", "pin")), "check": (source.check, ("control", "offline")),
               "stage-adopt": (source.stage_adopt, (*authority, "output", "pin")), "audit-adopted": (source.audit_adopted, (*authority, "output")),
               "audit-pair": (audit_pair, (*authority, "output")),
               "freeze": (None, ("control", "offline", "pin")), "check-host": (None, ("control", "offline", "pin")),
               "run": (None, ("control", "offline", "pin", "output"))}
    for action, (_, names) in actions.items():
        subparser = commands.add_parser(action)
        for name in names:
            subparser.add_argument(name, type=lambda value: Path(value).resolve())
        if action == "run":
            subparser.add_argument("role", choices=("oracle", "nop"))
    inputs = vars(parser.parse_args())
    action = inputs.pop("action")
    operation = actions[action][0]
    if operation is None:
        operate("check" if action == "check-host" else action, **inputs)
    else:
        with exact_spool_parent():
            operation(**inputs)
