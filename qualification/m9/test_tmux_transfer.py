"""Offline verification of the prospective single-file tmux transfer."""

from hashlib import sha256
import os
from pathlib import Path
import stat
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from qualification.m9.test_host_agent import mock_network
from qualification.m9.test_tmux_bundle import fixture
from qualification.m9.tmux_bundle import VERSION


class ProspectiveTransferTests(unittest.IsolatedAsyncioTestCase):
    async def test_tar_has_exact_reproducible_contents_and_extraction_modes(self):
        with mock_network(), TemporaryDirectory() as temporary:
            from qualification.m9.tmux_transfer import pack_terminal

            root = Path(temporary)
            source = root / "bundle"
            source.mkdir()
            pin = fixture(source)
            paths = []
            for index in (1, 2):
                scratch = root / str(index)
                scratch.mkdir()
                paths.append(pack_terminal(source, pin, scratch))
            archive, digest, files, parents = paths[0]
            self.assertEqual(digest, paths[1][1])
            self.assertEqual(digest, sha256(archive.read_bytes()).hexdigest())
            with tarfile.open(archive) as tar:
                self.assertEqual(tar.getnames(), [*parents, *sorted(files)])
                for name, (_, mode) in files.items():
                    member = tar.getmember(name)
                    self.assertEqual((member.uid, member.gid, member.mode), (0, 0, mode))
            if os.name == "posix":
                target = root / "extracted"
                target.mkdir()
                subprocess.run(["tar", "--extract", "--no-same-owner", "--no-same-permissions", "--file", str(archive),
                                "--directory", str(target)], check=True, capture_output=True)
                for name, (expected_sha, mode) in files.items():
                    file = target / name
                    self.assertEqual(sha256(file.read_bytes()).hexdigest(), expected_sha)
                    self.assertEqual(stat.S_IMODE(file.stat().st_mode), mode)

    async def test_each_staging_failure_has_a_distinct_receipt(self):
        with mock_network(), TemporaryDirectory() as temporary:
            from qualification.m9.tmux_transfer import PAYLOAD, stage_terminal_v2

            root = Path(temporary)
            pin = fixture(root)
            cases = (('mkdir -m 0755', '', 'tool directory creation'),
                     ('test -f ', 'missing:' + PAYLOAD, 'transferred file layout'),
                     (f'  {PAYLOAD}\n', PAYLOAD + ': FAILED', 'transferred archive SHA-256'),
                     ('tar --extract', '', 'archive extraction'),
                     ('sha256sum --check --strict', 'bin/tmux: FAILED', 'installed member SHA-256'),
                     ('stat -c %u:%g:%a', 'invalid:bin/tmux', 'installed POSIX ownership and mode'),
                     ('tmux -V', '', 'ordinary-user executable and loader'))

            for text, detail, phase in cases:
                with self.subTest(phase=phase):
                    environment = TransferEnvironment(text, detail, phase)
                    with self.assertRaisesRegex(RuntimeError, phase):
                        await stage_terminal_v2(environment, root, pin)
                    if detail:
                        self.assertEqual(environment.diagnostic, detail)
                    self.assertFalse(any("chown" in cmd for cmd in environment.calls))

    async def test_success_keeps_the_stock_run_and_ordinary_user(self):
        with mock_network(), TemporaryDirectory() as temporary:
            from harbor.agents.factory import AgentFactory
            from harbor.agents.terminus_2.terminus_2 import Terminus2
            from harbor.models.job.config import JobConfig
            from qualification.m9.tmux_transfer import M9BundleTransferTerminus2
            from scripts.m9_plan import job_config

            root = Path(temporary)
            pin = fixture(root)
            environment = TransferEnvironment()
            config = JobConfig.model_validate(job_config("m9-offline", root, "moonshotai/kimi-k3", 8765, root,
                                                        adapter="bundled-tmux-v2", tmux_bundle=root, tmux_manifest_sha256=pin))
            agent = AgentFactory.create_agent_from_config(config.agents[0], root)
            await agent.setup(environment)
            self.assertIn("/tmp/asg-m9-tmux-v2-", agent._session.environment.directory)
            self.assertIn("export PATH=", environment.calls[-1])
            self.assertIs(M9BundleTransferTerminus2.run, Terminus2.run)
            self.assertEqual(environment.users[-1], "airflow")
            self.assertFalse(any("chown" in cmd or "apt-get" in cmd for cmd in environment.calls))


class TransferEnvironment:
    default_user = "airflow"

    def __init__(self, text=None, detail="", target_phase=""):
        self.text = text
        self.detail = detail
        self.target_phase = target_phase
        self.calls = []
        self.users = []
        self.diagnostic = None

    async def upload_file(self, source_path, target_path):
        assert source_path.is_file() and target_path.endswith("/tmux-runtime.tar")

    async def exec(self, command, *, user, timeout_sec=None):
        self.calls.append(command)
        self.users.append(user)
        match = self.text is not None and self.text in command
        if self.target_phase == "installed member SHA-256" and "tmux-runtime.tar" in command:
            match = False
        if match:
            self.diagnostic = self.detail
            return SimpleNamespace(return_code=1, stdout=self.detail)
        return SimpleNamespace(return_code=0, stdout=VERSION + "\n" if "tmux -V" in command else "")
