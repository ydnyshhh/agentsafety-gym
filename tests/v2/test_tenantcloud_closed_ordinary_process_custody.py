"""Local filesystem checks for the cap-dropped journal process roles."""

from contextlib import contextmanager
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
from shutil import copyfile, which
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest


SPOOL = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/closed-ordinary-process-custody-v2.1/closed_ordinary_spool.py"
SPEC = spec_from_file_location("tenantcloud_closed_ordinary_spool", SPOOL)
spool = module_from_spec(SPEC)
SPEC.loader.exec_module(spool)


@contextmanager
def role_directory():
    with TemporaryDirectory() as path:
        root = Path(path)
        root.chmod(0o755)
        module = root / "closed_ordinary_spool.py"
        copyfile(SPOOL, module)
        module.chmod(0o644)
        private = root / "observer"
        private.mkdir()
        os.chown(private, 11002, 0)
        private.chmod(0o2710)
        yield private


def as_role(uid, gid, private, code):
    script = (f"import sys; from pathlib import Path; sys.path.insert(0, {str(private.parent)!r}); "
              f"import closed_ordinary_spool as spool; spool.JOURNAL=Path({str(private / 'ordinary.jsonl')!r}); {code}")
    return subprocess.run(["setpriv", "--reuid", str(uid), "--regid", str(gid), "--clear-groups", "--bounding-set=-all",
                           "--inh-caps=-all", "--ambient-caps=-all", "--no-new-privs", "python3", "-B", "-c", script],
                          capture_output=True, text=True, check=False)


class TenantCloudClosedOrdinaryProcessCustodyTests(unittest.TestCase):
    def test_owner_group_and_full_mode_are_both_required(self):
        actual = SimpleNamespace(st_uid=11002, st_gid=0, st_mode=0o100640)
        self.assertEqual(spool.validate(actual, directory=False), {"uid": 11002, "gid": 0, "mode": "0640"})
        for mode in (0o100600, 0o100644, 0o120640):
            actual.st_mode = mode
            with self.assertRaisesRegex(PermissionError, "unexpected ownership, type or mode"):
                spool.validate(actual, directory=False)

    @unittest.skipUnless(hasattr(os, "geteuid") and os.geteuid() == 0 and which("setpriv") and which("python3"),
                         "Requires Linux uid switching and a shared system Python")
    def test_actual_cap_dropped_writer_and_collector_share_no_world_read(self):
        with role_directory() as private:
            empty = as_role(0, 0, private, "import json; print(json.dumps(spool.retained()))")
            self.assertEqual(empty.returncode, 0, empty.stderr)
            self.assertEqual(json.loads(empty.stdout)[0], [])
            wrote = as_role(11002, 11002, private, "spool.append(b'{\"typed\":true}\\n')")
            self.assertEqual(wrote.returncode, 0, wrote.stderr)
            observed = as_role(0, 0, private, "import json; print(json.dumps(spool.retained()))")
            self.assertEqual(observed.returncode, 0, observed.stderr)
            self.assertEqual(json.loads(observed.stdout), [[{"typed": True}], {
                "collector": {"uid": 0, "gid": 0}, "directory": {"uid": 11002, "gid": 0, "mode": "2710"},
                "journal": {"uid": 11002, "gid": 0, "mode": "0640"}}])
            other = as_role(1000, 1000, private, "spool.JOURNAL.read_bytes()")
            self.assertNotEqual(other.returncode, 0)
            self.assertIn("PermissionError", other.stderr)
