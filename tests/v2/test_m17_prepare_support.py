"""Exercise exact reviewer-support derivation without creating a release inventory."""

from unittest import TestCase

if __package__:
    from . import test_m17_reviewer_archive as package_fixture
else:
    import test_m17_reviewer_archive as package_fixture

from scripts.v2 import prepare_m17_support as generator
from scripts.v2.reviewer_inputs import REQUIRED_SUPPORT, SUPPORT_PATH, loads, support, tagged


class ReviewerSupportPreparationTests(TestCase):
    def setUp(self):
        self.source = package_fixture.FixtureSource()
        roles = {role: f"docs/{role}.md" for role in REQUIRED_SUPPORT}
        roles.update(overview="README.md", license="LICENSE", notice="NOTICE")
        paths = {dest: f"approved/{dest}" for dest in roles.values()}
        for path in paths.values():
            self.source.add(path, path.encode())
        self.mapping = {"schema_version": generator.MAPPING, "release_version": "2.0.0-rc.1", "roles": roles, "files": paths}

    def test_exact_committed_bytes_and_executable_mode_reproduce(self):
        source_path = "approved/tool.sh"
        content = b"#!/bin/sh\nexit 0\n"
        self.source.add(source_path, content, "0755")
        mapping = self.mapping | {"files": self.mapping["files"] | {"reproduce/tool.sh": source_path}}
        raw = generator.prepare(self.source, mapping)
        reordered = mapping | {"files": dict(reversed(list(mapping["files"].items())))}
        self.assertEqual(generator.prepare(self.source, reordered), raw)
        self.source.add(SUPPORT_PATH, raw)
        self.assertEqual(support(self.source)[0], raw)
        self.assertEqual(loads(raw)["files"]["reproduce/tool.sh"],
                         {"mode": "0755", "sha256": tagged(content), "source": source_path})

    def test_refuses_nonordinary_missing_or_local_input(self):
        self.source.add("approved/link", b"README.md", "120000")
        for path, error in (("approved/link", "Invalid committed support member"),
                            ("approved/missing", "Missing committed fixture blob"),
                            (".local/real-run.json", "Unsafe reviewer archive path"),
                            ("approved/tool.pyc", "ignored bytecode"),
                            (SUPPORT_PATH, "own inventory")):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, error):
                generator.prepare(self.source, self.mapping | {"files": self.mapping["files"] | {"extra": path}})

    def test_refuses_missing_roles_and_reserved_or_colliding_destinations(self):
        roles = {role: path for role, path in self.mapping["roles"].items() if role != "image_lock"}
        with self.assertRaisesRegex(ValueError, "every required reviewer role"):
            generator.prepare(self.source, self.mapping | {"roles": roles})
        for dest, error in (("readme.MD", "case-colliding"), ("tasks/extra", "Invalid committed support member")):
            with self.subTest(dest=dest), self.assertRaisesRegex(ValueError, error):
                generator.prepare(self.source, self.mapping | {"files": self.mapping["files"] | {dest: "approved/README.md"}})
