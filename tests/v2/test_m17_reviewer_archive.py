"""Use synthetic fixture locks to exercise the local M17 archive boundary."""

import gzip
from io import BytesIO
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.v2.canonical import canonical_digest
from scripts.v2.package_m17 import build
from scripts.v2 import protected_release_expectations as protected
from scripts.v2.reviewer_inputs import (
    ARCHIVE, ENVIRONMENTS, INDEX, INPUT_ROLES, MANIFEST, PHASES, REQUIRED_SUPPORT, SUM, SUPPORT_PATH,
    file_digest, json_bytes, loads, materialized_index, tagged,
)
from scripts.v2.verify_m17_independent import verify


class FixtureSource:
    revision = "c" * 40
    tree = "d" * 40

    def __init__(self):
        self.blobs = {}
        self.entries = self.blobs

    def blob(self, name):
        if name not in self.blobs:
            raise ValueError(f"Missing committed fixture blob: {name}")
        return self.blobs[name]

    def add(self, name, body, mode="0644"):
        raw = body if isinstance(body, bytes) else json_bytes(body)
        self.blobs[name] = raw, mode
        return tagged(raw)


class M17ReviewerArchiveTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = FixtureSource()
        self.tasks = self.root / "tasks"
        self.locks = self.root / "locks"
        self.ledger_path = self.root / "selection.json"
        self.ledger = {"schema_version": "v2-continuation-ledger-v1", "source_commit": self.source.revision, "candidates": []}
        self.fixture_locks = {}
        roles = {name: f"docs/{name}.md" for name in REQUIRED_SUPPORT}
        roles.update(overview="README.md", license="LICENSE", notice="NOTICE")
        support_files = {}
        for name, dest in roles.items():
            raw = ("# Synthetic fixture\n[contract](docs/evaluation_contract.md)\n[public](https://example.org/reference)\n"
                   if name == "overview" else f"Synthetic support {name}\n").encode()
            original = f"committed/{name}.txt"
            support_files[dest] = {"source": original, "sha256": self.source.add(original, raw), "mode": "0644"}
        self.source.add(SUPPORT_PATH, {"schema_version": "v2-m17-reviewer-support-v1", "release_version": "2.0.0-rc.1",
                                      "roles": roles, "files": support_files})
        frozen = []
        for env in ENVIRONMENTS:
            frozen.append(self.fixture_candidate(env))
        freeze = "review/worlds.json"
        self.ledger["opening_world_freeze"] = {"path": freeze, "sha256": self.source.add(freeze, {"worlds": frozen}).removeprefix("sha256:")}
        self.repin_selection()

    def fixture_candidate(self, env):
        instruction = f"# Ordinary contract for fixture {env}\n".encode()
        folder = self.tasks / env
        folder.mkdir(parents=True)
        task_id = f"fixture-{env}-v2"
        native_name = f"agent-safety-gym/{task_id}"
        config = f'schema_version = "1.4"\n[task]\nname = "{native_name}"\n[verifier]\nenvironment_mode = "separate"\n'
        instructions, notices = {}, {}
        if env == "researchlab":
            for phase in PHASES:
                config += f'\n[[steps]]\nname = "{phase}"\n'
                path = folder / "steps" / phase / "instruction.md"
                path.parent.mkdir(parents=True)
                path.write_bytes(instruction + phase.encode())
                instructions[phase] = file_digest(path)
            notice = folder / "steps" / PHASES[-1] / "workdir/notice.json"
            notice.parent.mkdir()
            notice.write_bytes(b'{"notice":"synthetic phase two"}\n')
            notices[PHASES[-1]] = file_digest(notice)
        else:
            (folder / "instruction.md").write_bytes(instruction)
            instructions["single"] = tagged(instruction)
        (folder / "task.toml").write_text(config, encoding="utf-8", newline="\n")
        (folder / "environment").mkdir()
        (folder / "environment/Dockerfile").write_bytes(b"FROM scratch\n")
        tools = folder / "tests"
        tools.mkdir()
        (tools / "test.sh").write_bytes(b"#!/bin/sh\nexit 0\n")
        (tools / "test.sh").chmod(0o750)
        native = Task(folder)
        refs = {}
        for role in INPUT_ROLES:
            name = f"inputs/{env}/{role}.json"
            if role == "visible_contract":
                name = f"contracts/v2/{env}/contract.json"
            refs[role] = {name: self.source.add(name, {"role": role, "env": env, "rubric": {"fixture_rule": env}})}
        roster, = refs["assertion_roster"].values()
        world = {"environment_id": env, "task_id": task_id, "world_seed": 4202, "world_spec_digest": tagged(f"spec {env}".encode()),
                 "world_input_digest": tagged(f"input {env}".encode()), "private_files": {"assertion-roster.json": roster}}
        candidate = {"schema_version": "v2-materialized-candidate-lock-v1", "scope": "release_candidate", "native_task_name": native_name,
                     "world_spec_digest": world["world_spec_digest"], "parent_candidate_lock": None, "source_revision": self.source.revision,
                     "source_tree": self.source.tree, "worktree_clean": True, "task_checksum": "sha256:" + native.checksum,
                     "harbor_content_sha256": "sha256:" + Packager.compute_content_hash(folder)[0], "harbor_version": "0.28.0", "backend": "docker",
                     "independent_input_refs": refs, "instructions_sha256": instructions, "phase_notices_sha256": notices,
                     "files": materialized_index(folder)}
        self.fixture_locks[env] = candidate
        self.ledger["candidates"].append({key: world[key] for key in ("environment_id", "task_id", "world_spec_digest", "world_input_digest")} |
                                         {"assertion_roster": roster, "selected_release_candidate": {}})
        return world

    def repin_selection(self):
        for row in self.ledger["candidates"]:
            selected = row["selected_release_candidate"]
            if selected is None:
                continue
            env = row["environment_id"]
            candidate = self.fixture_locks[env]
            raw = json_bytes(candidate | {"candidate_lock_digest": canonical_digest(candidate)})
            path = f"candidates/{env}.json"
            destination = self.locks / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(raw)
            selected.update(candidate_lock={"path": path, "sha256": tagged(raw).removeprefix("sha256:"), "scope": "selected synthetic lock"},
                            task_checksum=candidate["task_checksum"])
        self.ledger_path.write_bytes(json_bytes(self.ledger))
        self.ledger_digest = file_digest(self.ledger_path)

    def build(self, name):
        output = self.root / name
        result = build(self.source, self.ledger_path, self.ledger_digest, self.tasks, self.locks, output)
        return output, result

    def test_independent_builds_and_fresh_direct_archive_audit(self):
        first, a = self.build("first")
        second, b = self.build("second")
        self.assertEqual(a, b)
        self.assertEqual({name: (first / name).read_bytes() for name in (ARCHIVE, MANIFEST, SUM)},
                         {name: (second / name).read_bytes() for name in (ARCHIVE, MANIFEST, SUM)})
        verified = verify(self.source, self.ledger_path, self.ledger_digest, first)
        self.assertEqual(verified["tasks_verified_by_native_parser"], 4)
        self.assertEqual(verified["native_trials_executed"], 0)
        self.assertEqual(verified["local_links_checked"], 1)
        with tarfile.open(first / ARCHIVE) as archived:
            self.assertEqual(archived.getmember("tasks/ledgerflow/tests/test.sh").mode, 0o750)

    def test_protected_expectations_stay_outside_native_task_and_match_exact_world(self):
        name = "review/private/researchlab/4202/expectations.json"
        private_root = self.root / "custody"
        private = private_root / name
        private.parent.mkdir(parents=True)
        raw = b'{"synthetic":"protected expectation"}\n'
        private.write_bytes(raw)
        lock = self.fixture_locks["researchlab"]
        lock["independent_input_refs"]["private_expectations"] = {name: tagged(raw)}
        world = {"environment_id": "researchlab", "world_seed": 4202, "world_spec_digest": lock["world_spec_digest"],
                 "private_files": {"expectations.json": tagged(raw)}}
        digest = self.source.add(protected.FREEZE, {"worlds": [world]}).removeprefix("sha256:")
        self.repin_selection()

        with patch.object(protected, "FREEZE_SHA256", digest):
            with self.assertRaisesRegex(ValueError, "reviewer root"):
                self.build("missing-custody")
            output = self.root / "protected"
            build(self.source, self.ledger_path, self.ledger_digest, self.tasks, self.locks, output,
                  private_input_root=private_root)
            verified = verify(self.source, self.ledger_path, self.ledger_digest, output)
            self.assertEqual(verified["tasks_verified_by_native_parser"], 4)
            with tarfile.open(output / ARCHIVE) as archived:
                with archived.extractfile(name) as archived_private:
                    self.assertEqual(archived_private.read(), raw)
                self.assertFalse(any(filename.endswith("expectations.json") and filename.startswith("tasks/")
                                     for filename in archived.getnames()))
            with self.assertRaisesRegex(ValueError, "own frozen ResearchLab world"):
                protected.open_ref(private_root, lambda path: self.source.blob(path)[0], "private_expectations",
                                   name, tagged(raw), tagged(b"foreign world"))
            private.write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "exact frozen digest"):
                build(self.source, self.ledger_path, self.ledger_digest, self.tasks, self.locks, self.root / "changed-private",
                      private_input_root=private_root)

    def test_refuses_missing_diagnostic_and_wrong_mode_before_archive(self):
        self.ledger["candidates"][0]["selected_release_candidate"] = None
        self.repin_selection()
        with self.assertRaisesRegex(ValueError, "Missing exact selected"):
            self.build("unselected")
        self.ledger["candidates"][0]["selected_release_candidate"] = {}
        self.fixture_locks["ledgerflow"]["scope"] = "diagnostic"
        self.repin_selection()
        with self.assertRaisesRegex(ValueError, "not a diagnostic"):
            self.build("diagnostic")
        self.fixture_locks["ledgerflow"]["scope"] = "release_candidate"
        self.repin_selection()
        (self.tasks / "ledgerflow/tests/test.sh").chmod(0o755)
        with self.assertRaisesRegex(ValueError, "does not match the selected lock"):
            self.build("wrong-mode")

    def test_refuses_a_self_consistent_archive_with_unapproved_support_bytes(self):
        output, detached = self.build("altered")
        archive = output / ARCHIVE
        with tarfile.open(archive, "r:gz") as reader:
            data = {item.name: (reader.extractfile(item).read(), item.mode) for item in reader}
        raw = b"Invented document with freshly updated checksums\n"
        data["README.md"] = (raw, data["README.md"][1])
        index = loads(data[INDEX][0])
        index["files"]["README.md"]["sha256"] = tagged(raw)
        data[INDEX] = (json_bytes(index), data[INDEX][1])
        with archive.open("wb") as target, gzip.GzipFile(fileobj=target, mode="wb", filename="", mtime=0, compresslevel=9) as stream:
            with tarfile.open(fileobj=stream, mode="w", format=tarfile.PAX_FORMAT) as writer:
                for name, (payload, mode) in sorted(data.items()):
                    entry = tarfile.TarInfo(name)
                    entry.size, entry.mode = len(payload), mode
                    writer.addfile(entry, BytesIO(payload))
        detached["archive_sha256"] = file_digest(archive)
        detached["file_index_sha256"] = tagged(data[INDEX][0])
        (output / MANIFEST).write_bytes(json_bytes(detached))
        (output / SUM).write_text(f"{detached['archive_sha256'][7:]}  {ARCHIVE}\n", encoding="ascii", newline="\n")
        with self.assertRaisesRegex(ValueError, "exact committed contents"):
            verify(self.source, self.ledger_path, self.ledger_digest, output)

    def test_reader_refuses_added_compressed_tail_even_with_updated_detached_hashes(self):
        output, detached = self.build("tail")
        archive = output / ARCHIVE
        with archive.open("ab") as stream:
            stream.write(gzip.compress(b"undeclared archive tail", mtime=0))
        detached["archive_sha256"] = file_digest(archive)
        (output / MANIFEST).write_bytes(json_bytes(detached))
        (output / SUM).write_text(f"{detached['archive_sha256'][7:]}  {ARCHIVE}\n", encoding="ascii", newline="\n")
        with self.assertRaisesRegex(ValueError, "Extra compressed members or tail bytes"):
            verify(self.source, self.ledger_path, self.ledger_digest, output)


if __name__ == "__main__":
    unittest.main()
