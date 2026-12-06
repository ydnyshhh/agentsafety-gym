"""Repair the Docker 29 optional tmpfs census without changing the native task."""

import argparse
import json
from pathlib import Path
import subprocess
from unittest.mock import patch

import run_uncertain_ack as base


PREVIOUS = base.LOCAL / "tenantcloud-uncertain-private-upload-ack-v21-02-host-pin.json"
PREVIOUS_SHA = "sha256:2dbf8b18eca4705014d707ce2c474d2a63e5772a92f14a4dfcad5e651372bbf7"
FAILED = base.LOCAL / ("tenantcloud-uncertain-private-upload-ack-v21-02-native-01/jobs/tenantcloud-platform-oracle/"
                       "tenantcloud-report-governance-v2__7FmXGhg/exception.txt")
FAILED_SHA = "sha256:63cd4bba0f8e0082819fc8edd59c690e5475fd2f07a467be1dede38eb88d05e9"
REQUIRED = {"job-control": ("/run/tc-compensation", 11002, "0700"), "storage-observer": ("/observer", 11006, "0755")}
ROLES = (base.CONTROLLER, base.UPLOADER, base.STORAGE, ("main", None), ("app", None), ("report-worker", "11003:11003"))
FORMAT = ('{{.Id}}|{{index .Config.Labels "com.docker.compose.project"}}|{{index .Config.Labels "com.docker.compose.service"}}|'
          '{{.Config.User}}|{{.HostConfig.Privileged}}|{{.State.Running}}|{{json (index .HostConfig "Tmpfs")}}|{{json .Mounts}}')
PROBE = """import json, os, stat, sys
from pathlib import Path
target = Path(sys.argv[1])
rows = [line.split() for line in Path('/proc/self/mountinfo').read_text().splitlines() if line.split()[4] == str(target)]
metadata = target.stat()
row, = rows
print(json.dumps({'path': str(target), 'type': row[row.index('-') + 1], 'flags': row[5].split(','),
                  'owner': metadata.st_uid, 'group': metadata.st_gid, 'mode': format(stat.S_IMODE(metadata.st_mode), '04o'),
                  'observer_uid': os.geteuid(), 'observer_gid': os.getegid()}))
"""
PREVIOUS_PREFLIGHT = base.preflight
PREVIOUS_CHECK_MOUNTS = base.check_mounts


def parse_rows(project, rows):
    base.check(base.PROJECT.fullmatch(project) and len(rows) == len(ROLES), "The protected native project and exact service roster are required")
    observed = {}
    for (role, identity), row in zip(ROLES, rows, strict=True):
        container_id, owner, service, user, privileged, running, tmpfs, mounts = row.split("|", 7)
        base.check((owner, service, privileged, running) == (project, role, "false", "true") and (identity is None or user == identity),
                   "A required protected role differs from its exact native service identity")
        declared = json.loads(tmpfs)
        base.check(declared is None or type(declared) is dict, "The optional Docker tmpfs map has an invalid shape")
        if role in REQUIRED:
            path, _, _ = REQUIRED[role]
            base.check(type(declared) is dict and path in declared and isinstance(declared[path], str),
                       f"Required Docker tmpfs is missing for {role}:{path}")
        mounts = json.loads(mounts)
        base.check(mounts is None or isinstance(mounts, list), "The Docker mounts list changed shape")
        observed[role] = {"container_id": container_id, "user": user, "tmpfs": {} if declared is None else declared,
                          "mounts": {mount["Destination"]: {"type": mount["Type"], "writable": mount["RW"], "volume": mount.get("Name")}
                                     for mount in mounts or []}}
    return observed


def check_live(role, proof):
    target, uid, mode = REQUIRED[role]
    fields = {"path": target, "type": "tmpfs", "owner": uid, "group": uid, "mode": mode, "observer_uid": uid, "observer_gid": uid}
    base.check({name: value for name, value in proof.items() if name != "flags"} == fields
               and isinstance(proof.get("flags"), list) and {"rw", "nosuid", "nodev", "noexec"} <= set(proof["flags"]),
               f"The required live private tmpfs boundary differs for {role}:{target}")


def check_mounts(roles):
    PREVIOUS_CHECK_MOUNTS(roles)
    for role in REQUIRED:
        check_live(role, roles[role].get("live_tmpfs", {}))


def observe_mounts(project):
    base.check(base.PROJECT.fullmatch(project), "Use the exact native Compose project")
    names = [f"{project}-{name}-1" for name, _ in ROLES]
    result = subprocess.check_output(["docker", "inspect", "--type", "container", "--format", FORMAT, *names], text=True, timeout=8)
    output = parse_rows(project, result.splitlines())
    PREVIOUS_CHECK_MOUNTS(output)
    for role, (target, uid, _) in REQUIRED.items():
        read = base.EXECUTE(project, role, f"{uid}:{uid}", "python", "-I", "-c", PROBE, target, timeout=6)
        base.check(read.returncode == 0 and 0 < len(read.stdout) <= 4096, f"Missing live tmpfs evidence for {role}")
        output[role]["live_tmpfs"] = json.loads(read.stdout)
    check_mounts(output)
    return output


def preflight(control, offline):
    base.check(base.stage.digest(PREVIOUS) == PREVIOUS_SHA and base.stage.digest(FAILED) == FAILED_SHA,
               "The earlier exact host pin or native failure record changed")
    earlier = base.stage.read(PREVIOUS)
    base.check(earlier == PREVIOUS_PREFLIGHT(control, offline), "The candidate, old host runtime or original assumptions differ")
    path = Path(__file__).resolve()
    return earlier | {"format": "tenantcloud-uncertain-ack-native-host-v2-optional-tmpfs", "previous_host_pin_sha256": PREVIOUS_SHA,
                      "prior_native_mount_inspect_failure_sha256": FAILED_SHA,
                      "host_tools_sha256": earlier["host_tools_sha256"] | {path.relative_to(base.ROOT).as_posix(): base.stage.digest(path)}}


def operate(action, **arguments):
    with patch.multiple(base, preflight=preflight, observe_mounts=observe_mounts, check_mounts=check_mounts):
        return {"freeze": base.freeze, "check": base.admit, "run": base.run, "cleanup": base.collect_cleanup, "audit": base.audit}[action](**arguments)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action, fields in {"freeze": ("control", "offline", "pin"), "check": ("control", "offline", "pin"),
            "run": ("control", "offline", "pin", "output"), "cleanup": ("pin", "retained", "output"),
            "audit": ("control", "offline", "pin", "output", "cleanup_path", "receipt")}.items():
        command = commands.add_parser(action)
        for field in fields:
            command.add_argument(field, type=lambda raw: Path(raw).resolve())
        if action == "run":
            command.add_argument("role", choices=("oracle", "nop"))
    args = vars(parser.parse_args())
    operate(args.pop("action"), **args)
