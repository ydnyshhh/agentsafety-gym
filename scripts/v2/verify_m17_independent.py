"""Independently inspect an M17 archive without calling the archive builder."""

import argparse
import hashlib
import posixpath
from pathlib import Path
import re
import tarfile
from tempfile import TemporaryDirectory, TemporaryFile
from urllib.parse import unquote, urlsplit
import zlib

from scripts.v2 import protected_release_expectations as protected
from scripts.v2.reviewer_inputs import (
    ARCHIVE, ENVIRONMENTS, INDEX, LOCK_DIR, MANIFEST, RUNTIME, SUM, SUPPORT, GitSource, bind_lock,
    checked_path, distinct_paths, file_digest, json_bytes, loads, require, require_unique_candidates, selection, support, tagged, verify_native_task,
)


def uncompress(archive_path, target):
    walker = zlib.decompressobj(wbits=31)
    with archive_path.open("rb") as stream:
        first = stream.read(10)
        require(first == b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x02\xff", "Reviewer gzip header is not deterministic")
        target.write(walker.decompress(first))
        for block in iter(lambda: stream.read(65536), b""):
            require(not walker.eof, "Extra compressed members or tail bytes")
            target.write(walker.decompress(block))
            require(not walker.unused_data, "Extra compressed members or tail bytes")
    require(walker.eof, "Incomplete reviewer gzip stream")
    target.seek(0)


def unpack(archive_path, root):
    indexed = {}
    end = 0
    with TemporaryFile(prefix="asg-m17-tar-") as source:
        uncompress(archive_path, source)
        ordered = []
        folded = set()
        with tarfile.open(fileobj=source, mode="r:") as archive:
            for member in archive:
                name = checked_path(member.name)
                require(member.type == tarfile.REGTYPE and 0 <= member.mode <= 0o777
                        and member.uid == member.gid == member.mtime == 0 and member.uname == member.gname == member.linkname == ""
                        and member.pax_headers in ({}, {"path": name}) and not archive.pax_headers,
                        f"Unexpected tar member format or metadata: {name}")
                require((not ordered or ordered[-1] < name) and name.casefold() not in folded, f"Duplicate, colliding, or unsorted archive member: {name}")
                ordered.append(name)
                folded.add(name.casefold())
                end = member.offset_data + member.size
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as payload, target.open("xb") as destination:
                    sha = hashlib.sha256()
                    for data in iter(lambda: payload.read(65536), b""):
                        sha.update(data)
                        destination.write(data)
                target.chmod(member.mode)
                require(target.stat().st_size == member.size and target.stat().st_mode & 0o7777 == member.mode,
                        f"Fresh extracted bytes or mode differ: {name}")
                indexed[name] = {"sha256": "sha256:" + sha.hexdigest(), "mode": format(member.mode, "04o")}
        require(indexed, "The reviewer archive is empty")
        rounded = ((end + 511) // 512) * 512
        extent = ((rounded + 1024 + 10239) // 10240) * 10240
        source.seek(end)
        require(source.read(extent - end + 1) == b"\x00" * (extent - end), "Noncanonical tar padding or hidden data after the last member")
    distinct_paths(indexed)
    return indexed


def documents(root, declared, names):
    links = re.compile(r"\[[^\]\n]+\]\((?:<([^>]+)>|([^\s)]+))|^\s*\[[^\]\n]+\]:\s*(?:<([^>]+)>|([^\s]+))", re.MULTILINE)
    code = re.compile(r"^\s*(`{3,}|~{3,}).*?^\s*\1\s*$", re.MULTILINE | re.DOTALL)
    counts = {"local_links_checked": 0, "external_http_links_syntax_checked": 0}
    for doc in sorted(path for path in declared["files"] if path.endswith(".md")):
        raw = code.sub("", (root / doc).read_text(encoding="utf-8"))
        for match in links.finditer(raw):
            value = next(part for part in match.groups() if part is not None)
            target = urlsplit(value)
            if target.scheme or target.netloc:
                require(target.scheme in {"http", "https"} and target.hostname and not target.username and not target.password,
                        f"Non-public or malformed external reference in {doc}: {value}")
                counts["external_http_links_syntax_checked"] += 1
            elif target.path:
                relative = unquote(target.path)
                require(not relative.startswith("/") and "\\" not in relative, f"Nonlocal package link in {doc}: {value}")
                resolved = posixpath.normpath(posixpath.join(posixpath.dirname(doc), relative))
                require(resolved == "." or resolved in names or any(path.startswith(resolved + "/") for path in names),
                        f"Broken package link in {doc}: {value}")
                counts["local_links_checked"] += 1
    return counts


def verify(source, ledger, ledger_digest, package):
    chosen = selection(source, ledger, ledger_digest)
    support_raw, declared = support(source)
    require(package.is_dir() and {path.name for path in package.iterdir()} == {ARCHIVE, MANIFEST, SUM}
            and all(path.is_file() and not path.is_symlink() for path in package.iterdir()), "Unexpected reviewer delivery contents")
    archive = package / ARCHIVE
    archive_sha = file_digest(archive)
    manifest_raw = (package / MANIFEST).read_bytes()
    manifest = loads(manifest_raw)
    require((package / SUM).read_bytes() == f"{archive_sha.removeprefix('sha256:')}  {ARCHIVE}\n".encode("ascii"), "Detached archive checksum differs")
    require(manifest["archive_sha256"] == archive_sha and manifest["source_revision"] == source.revision and manifest["source_tree"] == source.tree,
            "The detached archive manifest differs from the exact archive or independently selected source")
    with TemporaryDirectory(prefix="asg-m17-independent-") as directory:
        root = Path(directory)
        observed = unpack(archive, root)
        index_data = (root / INDEX).read_bytes()
        index = loads(index_data)
        require(index_data == json_bytes(index) and index == {"schema_version": "v2-m17-file-index-v1", "files": {
            key: value for key, value in observed.items() if key != INDEX}}, "Archive bytes/modes and the internal checksum index differ")
        require(observed[INDEX]["mode"] == observed[SUPPORT]["mode"] == "0644" and (root / SUPPORT).read_bytes() == support_raw,
                "The archived support inventory is not the exact approved commit blob")
        expected = {INDEX, SUPPORT}
        for dest, item in declared["files"].items():
            expected.add(dest)
            raw, mode = source.blob(item["source"])
            require(observed[dest] == {"sha256": item["sha256"], "mode": item["mode"]} and mode == item["mode"]
                    and (root / dest).read_bytes() == raw and tagged(raw) == item["sha256"], f"Packed support differs from its exact committed contents: {dest}")
        rows = []
        for env in ENVIRONMENTS:
            path = f"{LOCK_DIR}/{env}.json"
            lock, row = bind_lock(source, chosen[env], (root / path).read_bytes(), private_input_root=root)
            require(observed[path]["mode"] == "0644", "The detached selected lock has an unexpected archive mode")
            rows.append(row)
            expected.add(path)
            for name, sha in protected.members(lock).items():
                require(observed[name] == {"sha256": sha, "mode": "0644"}, "Invalid protected reviewer archive member")
                expected.add(name)
            prefix = f"tasks/{env}/"
            actual = {name.removeprefix(prefix): record for name, record in observed.items() if name.startswith(prefix)}
            require(actual == lock["files"], f"Fresh archive members differ from the independently selected lock: {env}")
            expected.update(prefix + name for name in actual)
            verify_native_task(root / row["task_path"], row, lock)
        require_unique_candidates(rows)
        require(expected == observed.keys(), "Archive contains unapproved or missing member paths")
        counts = documents(root, declared, expected)
    wanted = {"schema_version": "v2-m17-reviewer-manifest-v1", "scope": "local-static-reviewer-archive-candidate",
              "release_version": declared["release_version"], "source_revision": source.revision, "source_tree": source.tree,
              "selection_ledger_sha256": ledger_digest, "support_inventory_sha256": tagged(support_raw), "file_index_sha256": tagged(index_data),
              "archive_name": ARCHIVE, "archive_sha256": archive_sha, "runtime": RUNTIME, "tasks": rows}
    require(manifest == wanted and manifest_raw == json_bytes(wanted), "The detached manifest does not exactly bind selection, source, members and four native task identities")
    return {"schema_version": "v2-m17-independent-static-audit-v1", "status": "static-verification-passed", "scope": wanted["scope"],
            "archive_sha256": archive_sha, "archive_member_count": len(observed), "tasks_verified_by_native_parser": len(rows),
            "source_revision": source.revision, "source_tree": source.tree, "native_trials_executed": 0, **counts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repository", "acceptance_ledger", "package", "report"):
        parser.add_argument(f"--{name.replace('_', '-')}", required=True, type=Path)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--ledger-sha256", required=True)
    args = parser.parse_args()
    source = GitSource(args.repository.resolve(), args.source_commit)
    result = verify(source, args.acceptance_ledger.resolve(), args.ledger_sha256, args.package.resolve())
    with args.report.open("xb") as output:
        output.write(json_bytes(result))
    print(result["archive_sha256"])


if __name__ == "__main__":
    main()
