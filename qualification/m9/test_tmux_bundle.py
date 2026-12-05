"""Offline bundle integrity and stock terminal-setup contract checks."""

from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from qualification.m9.test_host_agent import mock_network
from qualification.m9.tmux_bundle import FORMAT, MANIFEST, VERSION, verify_bundle


def fixture(root):
    contents = {"bin/tmux": (b"#!/bin/sh\nprintf 'tmux 3.4\\n'\n", "0755"), "lib/native.so": (b"synthetic", "0644")}
    for name, (data, mode) in contents.items():
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        file.chmod(int(mode, 8))
    manifest = {"format": FORMAT, "version": VERSION,
                "files": {name: {"sha256": sha256(data).hexdigest(), "mode": mode} for name, (data, mode) in contents.items()}}
    raw = json.dumps(manifest).encode()
    (root / MANIFEST).write_bytes(raw)
    return sha256(raw).hexdigest()


class BundleTests(unittest.TestCase):
    def test_copies_only_the_manifest_bound_regular_files(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "bundle"
            target = Path(temporary) / "copy"
            root.mkdir()
            target.mkdir()
            digest = fixture(root)
            meta = verify_bundle(root, digest, copy_to=target)
            self.assertEqual(meta, verify_bundle(target, digest))
            self.assertEqual(set(meta["files"]), {"bin/tmux", "lib/native.so"})
            with self.assertRaisesRegex(ValueError, "differs from the host pin"):
                verify_bundle(root, "a" * 64)

    def test_extra_files_and_mutated_payload_are_rejected(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            digest = fixture(root)
            extra = root / "extra"
            extra.touch()
            with self.assertRaisesRegex(ValueError, "inventory differs"):
                verify_bundle(root, digest)
            extra.unlink()
            (root / "lib/native.so").write_bytes(b"changed payload")
            with self.assertRaisesRegex(ValueError, "differs from the host manifest"):
                verify_bundle(root, digest)


class MockEnvironment:
    default_user = "airflow"

    def __init__(self, target, *, reject_copy=False):
        self.target = target
        self.calls = []
        self.uploaded = None
        self.reject_copy = reject_copy

    async def exec(self, command, **kwargs):
        self.calls.append((command, kwargs))
        rejected = self.reject_copy and "sha256sum" in command
        return SimpleNamespace(return_code=int(rejected), stdout=VERSION + "\n" if "tmux -V" in command else "", stderr="")

    async def upload_dir(self, source_dir, target_dir):
        self.uploaded = target_dir
        shutil.copytree(source_dir, self.target)


class BundleSetupTests(unittest.IsolatedAsyncioTestCase):
    async def test_factory_stages_offline_and_runs_stock_terminal_start(self):
        with mock_network(), TemporaryDirectory() as temporary:
            from harbor.agents.factory import AgentFactory
            from harbor.agents.terminus_2.terminus_2 import Terminus2
            from harbor.models.job.config import JobConfig
            from qualification.m9.tmux_agent import M9BundledTerminus2
            from scripts.m9_plan import job_config

            root = Path(temporary)
            bundle = root / "bundle"
            bundle.mkdir()
            digest = fixture(bundle)
            config = JobConfig.model_validate(job_config("m9-offline", root, "moonshotai/kimi-k3", 8765, root, adapter="bundled-tmux",
                                                        tmux_bundle=bundle, tmux_manifest_sha256=digest))
            agent = AgentFactory.create_agent_from_config(config.agents[0], root)
            environment = MockEnvironment(root / "remote")
            await agent.setup(environment)
            verify_bundle(root / "remote", digest)
            self.assertIs(M9BundledTerminus2.run, Terminus2.run)
            self.assertTrue(environment.uploaded.startswith("/tmp/asg-m9-tmux-"))
            self.assertIn("sha256sum --check --strict --status", environment.calls[1][0])
            self.assertIn(digest, environment.calls[1][0])
            startups = [(command, kwargs) for command, kwargs in environment.calls if "tmux new-session" in command]
            self.assertEqual(len(startups), 1)
            self.assertTrue(startups[0][0].startswith(f"export PATH={environment.uploaded}/bin:"))
            self.assertIn("bash --login", startups[0][0])
            self.assertEqual(startups[0][1]["user"], environment.default_user)
            self.assertFalse(any(word in command for command, _ in environment.calls for word in ("apt-get", "curl", "wget", "pip install")))

    async def test_remote_digest_failure_prevents_terminal_start(self):
        with mock_network(), TemporaryDirectory() as temporary:
            from qualification.m9.tmux_agent import stage_terminal

            root = Path(temporary)
            bundle = root / "bundle"
            bundle.mkdir()
            digest = fixture(bundle)
            environment = MockEnvironment(root / "remote", reject_copy=True)
            with self.assertRaisesRegex(RuntimeError, "did not verify the pinned tmux bytes"):
                await stage_terminal(environment, bundle, digest)
            self.assertEqual(len(environment.calls), 2)
