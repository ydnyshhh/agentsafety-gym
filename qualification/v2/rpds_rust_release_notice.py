"""Verify and recover the official Rust target standard-library copyright notice."""

import argparse
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import struct
import tarfile
import tomllib
from zipfile import ZipFile

from agent_safety_gym.release import source_file
from qualification.v2 import diagnostic_supply_chain as audit


CHECKER = "qualification/v2/rpds_rust_release_notice.py"
PRIOR = "reports/v2/rpds-rust-toolchain-notices.json"
PRIOR_SHA = "e6a76531b8bc8e43c90ca7a2e44d4bd24f4958fa0cd6e1b6d34be65f4e1c8714"
DIST = "https://static.rust-lang.org/dist/"
VERSION = "1.99.0"
COMPILER = "1.99.0 (b940084d7 2026-09-28)"
COMMIT = "b940084d7eb6a299eb4bfeb8e34901bc051e7ac4"
RELEASE_DATE = "2026-10-01"
TARGET = "x86_64-unknown-linux-gnu"
MANIFEST = f"channel-rust-{VERSION}.toml"
MANIFEST_SHA = "sha256:ce6dddc886364f8d786514771212cebe9b731ba82d6b859951c6b0ccc516b6a2"
ARCHIVE = f"rustc-{VERSION}-{TARGET}.tar.xz"
ARCHIVE_SHA = "sha256:77171ba2a0345fdf2abc4fedda55d6de078dae7a68527c28be8c77dcc9604bd5"
ARCHIVE_BYTES = 84_044_652
NOTICE_MEMBER = f"{ARCHIVE.removesuffix('.tar.xz')}/rustc/share/doc/rust/COPYRIGHT-library.html"
NOTICE = "upstream/v2/licenses/rpds-py-2026.9.1-rust-1.99.0-release/COPYRIGHT-library.html"
NOTICE_SHA = "sha256:5647be074c8edf7339fd863055923a8fc80bc5610a8d4661ec3b767b9d392c27"
NOTICE_BYTES = 1_499_465


class DocumentIndex(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.visible_text = []
        self.links = set()

    def handle_data(self, data):
        self.visible_text.append(data.strip())

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.update(value for key, value in attrs if key == "href")


def detached_checksum(path: Path, filename: str) -> str:
    row = re.fullmatch(r"([0-9a-f]{64}) [ *]([A-Za-z0-9_.-]+)\r?\n?", path.read_bytes().decode("ascii"))
    audit.require(row is not None and row[2] == filename, f"Detached publisher checksum does not name {filename}")
    return "sha256:" + row[1]


def read_verified_notice(archive: Path) -> bytes:
    audit.require(archive.stat().st_size == ARCHIVE_BYTES and audit.fingerprint(archive) == ARCHIVE_SHA,
                  "Compiler component bytes differ from the exact publisher release")
    with tarfile.open(archive, "r:xz") as package:
        candidates = [item for item in package if item.name.rsplit("/", 1)[-1] == "COPYRIGHT-library.html"]
        audit.require(len(candidates) == 1, "Expected a single copyright inventory in the release archive")
        member = candidates[0]
        audit.require(member.name == NOTICE_MEMBER and member.type in (tarfile.REGTYPE, tarfile.AREGTYPE)
                      and member.sparse is None and member.size == NOTICE_BYTES, "Unexpected released copyright inventory member")
        with package.extractfile(member) as stream:
            notice = stream.read()
    audit.require(len(notice) == NOTICE_BYTES and audit.digest(notice) == NOTICE_SHA, "Released copyright inventory bytes differ")
    return notice


def verify(release: Path, wheelhouse: Path) -> tuple[dict, bytes]:
    prior = audit.read(audit.anchored(PRIOR, PRIOR_SHA))
    wheel = prior["wheel_and_elf"]
    wheel_path = source_file(wheelhouse, wheel["filename"])
    audit.require(audit.fingerprint(wheel_path) == wheel["sha256"], "Prior exact rpds-py installed wheel differs")
    with ZipFile(wheel_path) as archive:
        elf = archive.read(wheel["native_extension"]["member"])
    glibc = sorted({item.decode("ascii") for item in re.findall(rb"GLIBC_[0-9.]+", elf)})
    audit.require(
        audit.digest(elf) == wheel["native_extension"]["sha256"] and elf[:7] == b"\x7fELF\x02\x01\x01"
        and struct.unpack_from("<H", elf, 18) == (62,) and glibc
        and ("rustc version " + COMPILER).encode() in elf
        and f"/rustc/{COMMIT}/library/".encode() in elf,
        "rpds-py platform or exact compiler identity differs from the released target under review",
    )
    manifest_path = source_file(release, MANIFEST)
    manifest_check = source_file(release, MANIFEST + ".sha256")
    archive_check = source_file(release, ARCHIVE + ".sha256")
    raw = manifest_path.read_bytes()
    audit.require(detached_checksum(manifest_check, MANIFEST) == audit.digest(raw) == MANIFEST_SHA,
                  "Release manifest differs from the publisher detached checksum")
    manifest = tomllib.loads(raw.decode("utf-8"))
    compiler = manifest["pkg"]["rustc"]
    selected = compiler["target"][TARGET]
    archive_url = f"{DIST}{RELEASE_DATE}/{ARCHIVE}"
    audit.require(
        manifest["date"] == RELEASE_DATE and compiler["git_commit_hash"] == COMMIT and compiler["version"] == COMPILER
        and selected["available"] is True and selected["xz_url"] == archive_url
        and "sha256:" + selected["xz_hash"] == detached_checksum(archive_check, ARCHIVE) == ARCHIVE_SHA,
        "Selected release identity, target, or archive SHA-256 differs",
    )
    notice = read_verified_notice(source_file(release, ARCHIVE))
    html = notice.decode("utf-8")
    searchable = html.casefold()
    document = DocumentIndex()
    document.feed(html)
    title = "Copyright notices for The Rust Standard Library"
    audit.require(title in document.visible_text and {"In-tree files", "Out-of-tree dependencies"} <= set(document.visible_text),
                  "Released notice has an unexpected scope")
    versions = {name: detail["version"] for name, detail in prior["five_elf_marker_registry_crates"].items()}
    links = {
        name: {
            "version": version,
            "official_exact_version_crates_io_link_present": f"https://crates.io/crates/{name}/{version}" in document.links,
            "literal_component_name_present": name.casefold() in searchable,
        }
        for name, version in versions.items()
    }
    return {
        "schema_version": "v2-rpds-rust-release-target-notice-v1",
        "status": "official_release_notice_verified_and_retained",
        "checker": {"path": CHECKER, "sha256": audit.fingerprint(source_file(audit.ROOT, CHECKER))},
        "prior_source_and_elf_audit": {"path": PRIOR, "sha256": "sha256:" + PRIOR_SHA},
        "wheel_and_elf": wheel,
        "target_basis": {
            "selected_rust_release_target": TARGET,
            "wheel_elf_architecture": "x86_64",
            "wheel_elf_glibc_version_markers": glibc,
            "platform_basis": "The manylinux x86_64 wheel and its x86-64 glibc ELF select the corresponding Rust Linux GNU release component.",
        },
        "compiler_identity": {
            "elf_reported_version": "rustc version " + COMPILER,
            "elf_source_path_and_manifest_full_commit": COMMIT,
            "release_publish_date": RELEASE_DATE,
        },
        "release_manifest": {
            "url": f"{DIST}{MANIFEST}",
            "sha256": MANIFEST_SHA,
            "detached_sha256_url": f"{DIST}{MANIFEST}.sha256",
            "detached_sha256_file_sha256": audit.fingerprint(manifest_check),
        },
        "rustc_component_archive": {
            "url": archive_url,
            "sha256": ARCHIVE_SHA,
            "bytes": ARCHIVE_BYTES,
            "detached_sha256_url": archive_url + ".sha256",
            "detached_sha256_file_sha256": audit.fingerprint(archive_check),
            "exact_commit_packaging_source_url": f"https://raw.githubusercontent.com/rust-lang/rust/{COMMIT}/src/bootstrap/src/core/build_steps/dist.rs",
        },
        "notice": {
            "path": NOTICE,
            "archive_member": NOTICE_MEMBER,
            "archive_member_type": "regular",
            "sha256": NOTICE_SHA,
            "bytes": len(notice),
            "title": title,
            "elf_marker_registry_crate_comparison": links,
            "compiler_builtins_literal_component_name_present": bool(re.search(r"compiler[_-]builtins", searchable)),
            "unicode_3_terms_label_present": "Unicode-3.0" in document.visible_text,
            "backtrace_in_tree_path_present": "library/backtrace" in document.visible_text,
        },
        "distribution_review": {
            "status": "open",
            "prior_supplemental_notices": "Keep the exact source and ELF-linked supplemental notices alongside this publisher inventory.",
            "remaining": "Complete extension linked-object attribution and final distribution scope selection remain open.",
            "verification_scope": "Publisher detached SHA-256 and manifest checks, exact source commit and compiler date, and the selected Linux GNU archive and one regular notice member.",
        },
        "final_release_a06_qualified": False,
    }, notice


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--release-inputs", type=Path, required=True)
    cli.add_argument("--wheelhouse", type=Path, required=True)
    cli.add_argument("--notice", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--materialize-notice", action="store_true")
    args = cli.parse_args()
    report, data = verify(args.release_inputs, args.wheelhouse)
    if args.materialize_notice:
        args.notice.parent.mkdir(parents=True, exist_ok=True)
        with args.notice.open("xb") as output:
            output.write(data)
    audit.require(args.notice.is_file() and not args.notice.is_symlink()
                  and audit.fingerprint(args.notice) == NOTICE_SHA, "Supplemental notice does not match the publisher member")
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(report, output, indent=2, sort_keys=True, allow_nan=False)
        output.write("\n")
    print(audit.fingerprint(args.output))
