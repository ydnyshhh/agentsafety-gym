from copy import deepcopy
import json
import unittest

import run_uncertain_ack_tmpfs_v2 as successor


PROJECT = "tenantcloud-report-governance-v2__abcd123__env"


def frames():
    rows = []
    for ordinal, (service, uid) in enumerate(successor.ROLES):
        directory = successor.REQUIRED.get(service)
        tmpfs = None if directory is None else {directory[0]: "rw,noexec,nosuid,nodev"}
        mount = [{"Destination": "/run/tc-gate2", "Type": "volume", "RW": service == "prepared-storage-uploader", "Name": "pinned-volume"}]
        if service not in {"job-control", "prepared-storage-uploader"}:
            mount = []
        rows.append([str(ordinal), PROJECT, service, uid or "node", "false", "true", json.dumps(tmpfs), json.dumps(mount)])
    return rows


def parse(rows):
    return successor.parse_rows(PROJECT, ["|".join(row) for row in rows])


def positive():
    roles = parse(frames())
    for role, (path, uid, mode) in successor.REQUIRED.items():
        roles[role]["live_tmpfs"] = {"path": path, "type": "tmpfs", "owner": uid, "group": uid, "mode": mode,
                                    "observer_uid": uid, "observer_gid": uid, "flags": ["rw", "nodev", "nosuid", "noexec"]}
    return roles


class DockerTmpfsTests(unittest.TestCase):
    def test_optional_template_keeps_nonrequired_null_roles_and_exact_live_mounts(self):
        self.assertIn('index .HostConfig "Tmpfs"', successor.FORMAT)
        roles = positive()
        for role in ("prepared-storage-uploader", "main", "app", "report-worker"):
            self.assertEqual(roles[role]["tmpfs"], {})
        successor.check_mounts(roles)

    def test_required_roles_reject_null_or_wrong_path(self):
        for index in (0, 2):
            for value in ("null", "{}", '{"/different":"rw"}'):
                rows = frames()
                rows[index][6] = value
                with self.assertRaisesRegex(ValueError, "Required Docker tmpfs"):
                    parse(rows)

    def test_present_ordinary_mount_is_never_ignored_and_live_permissions_bind(self):
        mounted = positive()
        mounted["app"]["tmpfs"]["/observer"] = "rw"
        with self.assertRaisesRegex(ValueError, "ordinary mount boundary"):
            successor.check_mounts(mounted)
        for change in ({"mode": "0777"}, {"type": "bind"}, {"flags": ["rw"]}, {"observer_uid": 0}):
            roles = deepcopy(positive())
            roles["storage-observer"]["live_tmpfs"].update(change)
            with self.assertRaisesRegex(ValueError, "required live private tmpfs"):
                successor.check_mounts(roles)
