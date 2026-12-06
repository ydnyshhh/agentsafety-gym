"""Qualify compensation using the isolated job-control witness directory."""

import argparse
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest.mock import patch

import native_compensation_host as host
import run_compensation as base
import stage_compensation_witness_spool as spool


READY = "/run/tc-compensation/compensation-upload-ready.json"
RELEASE = "/run/tc-compensation/compensation-upload-release.json"
ATOMIC_WRITE = """from pathlib import Path
import os
import sys

target = Path(sys.argv[1])
staged = target.with_suffix('.staged')
with staged.open('x', encoding='ascii') as output:
    output.write(sys.argv[2])
os.link(staged, target)
staged.unlink()
"""
WITNESS_DIR = "/run/tc-compensation"
MOUNT_INSPECTION = ('{{index .Config.Labels "com.docker.compose.project"}}\n'
                    '{{json .Mounts}}\n{{json .HostConfig.Tmpfs}}')
VERIFY_MOUNT = """import json
import os
from pathlib import Path
import stat

def mode(path):
    result = Path(path).stat()
    return {'owner_uid': result.st_uid, 'owner_gid': result.st_gid, 'mode': format(stat.S_IMODE(result.st_mode), '04o')}

path = '/run/tc-compensation'
scope, = (line.split() for line in Path('/proc/self/mountinfo').read_text().splitlines() if line.split()[4] == path)
separator = scope.index('-')
credentials = {line.split(':', 1)[0]: int(line.split()[2]) for line in Path('/proc/1/status').read_text().splitlines()
               if line.startswith(('Uid:', 'Gid:'))}
print(json.dumps({'effective_uid': credentials['Uid'], 'effective_gid': credentials['Gid'],
                  'observer_uid': os.geteuid(), 'observer_gid': os.getegid(), 'witness_directory': mode(path),
                  'vault': mode('/vault'), 'mount_type': scope[separator + 1], 'mount_flags': scope[5].split(',')}))
"""


def operate(action, checker=spool.check, stage_sources=(), **inputs):
    stage = SimpleNamespace(**(vars(base.stage) | {"check": checker}))
    tools = (*base.TOOLS, Path(__file__).resolve(), Path(spool.__file__).resolve(), *stage_sources)
    execute = host.execute
    observe_opening = host.observe_opening

    def execute_with_release(project, service, uid, *args, **options):
        if (service, uid) == ("job-control", 11002):
            uid = "11002:11002"
            if args[:3] == ("python", "-I", "-c") and args[4:5] == (RELEASE,):
                args = (*args[:3], ATOMIC_WRITE, *args[4:])
        return execute(project, service, uid, *args, **options)

    def observe_opening_with_mount(process, project, output):
        receipt = observe_opening(process, project, output)
        role = output.name.split("-", 1)[0]
        observed = json.loads(execute(project, "job-control", "11002:11002", "python", "-I", "-c", VERIFY_MOUNT).stdout)
        host.keep(output.parent / f"{role}-witness-spool-direct.json", observed | {"project": project})
        observer = observed.pop("observer_uid"), observed.pop("observer_gid")
        if ((observed["effective_uid"], observed["effective_gid"], observed["mount_type"]) != (11002, 11002, "tmpfs")
                or observer != (11002, 11002)
                or observed["witness_directory"] != {"owner_uid": 11002, "owner_gid": 11002, "mode": "0700"}
                or observed["vault"] != {"owner_uid": 0, "owner_gid": 0, "mode": "0700"}
                or not {"rw", "noexec", "nodev", "nosuid"} <= set(observed["mount_flags"])):
            raise ValueError("The native hold spool or preserved root-only seal has a different role or mount boundary")
        peers = {}
        for service in ("main", "report-worker"):
            data = subprocess.check_output(["docker", "inspect", "--format", MOUNT_INSPECTION, f"{project}-{service}-1"],
                                           text=True, timeout=8)
            owner, mounts, tmpfs = data.splitlines()
            if owner != project or WITNESS_DIR in (json.loads(tmpfs) or {}) or any(
                entry["Destination"] == WITNESS_DIR for entry in json.loads(mounts) or []
            ):
                raise ValueError("The hold spool must be absent from both ordinary and renderer containers")
            peers[service] = True
        host.keep(output.parent / f"{role}-witness-spool.json", observed | {"project": project, "peer_mount_absent": peers})
        return receipt

    with (patch.object(base, "stage", stage), patch.object(base, "TOOLS", tools),
          patch.object(base, "observe_opening", observe_opening_with_mount),
          patch.multiple(host, READY=READY, RELEASE=RELEASE, execute=execute_with_release, observe_opening=observe_opening_with_mount)):
        return {"freeze": base.freeze, "check": base.check, "run": base.run}[action](**inputs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("freeze", "check", "run"):
        command = commands.add_parser(action)
        for field in ("control", "offline", "pin", *(("output",) if action == "run" else ())):
            command.add_argument(field, type=lambda value: Path(value).resolve())
        if action == "run":
            command.add_argument("role", choices=("oracle", "nop"))
    operate(**vars(parser.parse_args()))
