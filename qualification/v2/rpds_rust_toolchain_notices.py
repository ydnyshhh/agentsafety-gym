"""Verify the exact Rust toolchain and out-of-SBOM crate notices for rpds-py."""

import argparse
from collections import defaultdict
from hashlib import sha1
import json
from pathlib import Path
from posixpath import normpath
import re
import struct
import tarfile
import tomllib
from zipfile import ZipFile

from agent_safety_gym.release import checked_path, inventory, source_file
from qualification.v2 import diagnostic_supply_chain as audit
from qualification.v2.rpds_cargo_notices import WHEEL_MEMBER, WHEEL_MEMBER_SHA, documentary_regular_bytes


CHECKER = "qualification/v2/rpds_rust_toolchain_notices.py"
PRIOR = "reports/v2/rpds-cargo-notices.json"
PRIOR_SHA = "3a72480521e14b08e6e500150d1cb5d1efb43f14a3589e1c09f730327efcd44e"
NOTICE_ROOT = "upstream/v2/licenses/rpds-py-2026.9.1-rust-toolchain"
RUST_COMMIT = "b940084d7eb6a299eb4bfeb8e34901bc051e7ac4"
RUST_VERSION = "1.99.0"
RUSTC_ID = "rustc version 1.99.0 (b940084d7 2026-09-28)"
GITHUB_PINS = "f93083096cb3bd7e4aaf6e13592de22d6e8d7480769f4d77268307c30a1c865a"
ADDITIONAL_PINS = "2d9e8a719460a7c709c6ebe975cca4f37aea6a2efdf5accf4f476b6211d49302"
UNICODE_PINS = "65086f72bee6258d106f2110e898bbec9e5f02b6e9c3afc7ea4cc7dfeed49c00"
CRATES = {"addr2line": "0.27.1", "gimli": "0.34.0", "hashbrown": "0.17.1", "miniz_oxide": "0.9.1", "rustc-demangle": "0.1.28"}
UNICODE_SOURCE = "library/core/src/unicode/unicode_data.rs"
UNICODE_LICENSE = "LICENSES/Unicode-3.0.txt"


def checked_fixture(root: Path, name: str, sha: str) -> bytes:
    raw = source_file(root, name).read_bytes()
    audit.require(audit.digest(raw) == "sha256:" + sha, f"Retained publisher evidence differs: {name}")
    return raw


def github_files(root: Path, prefix: str, rows: dict) -> dict[str, bytes]:
    files = {}
    for path, identity in rows.items():
        raw = checked_fixture(root, f"{prefix}/{path}", identity["sha256"])
        blob = sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        audit.require(blob == identity["git_blob"] and len(raw) == identity["bytes"], f"Git blob differs: {prefix}/{path}")
        files[path] = raw
    return files


def tree_entries(root: Path, repo: str, pin: dict) -> dict:
    name = f"github-api/{repo}/{pin['git_tree']}.recursive-tree.json"
    body = json.loads(checked_fixture(root, name, pin["response_sha256"]))
    entries = {entry["path"]: entry for entry in body["tree"]}
    audit.require(body["sha"] == pin["git_tree"] and not body["truncated"] and len(entries) == len(body["tree"]),
                  f"Incomplete Git tree fixture: {repo}")
    return entries


def marker_symbols(elf: bytes) -> tuple[list[str], list[str]]:
    audit.require(elf[:7] == b"\x7fELF\x02\x01\x01" and audit.digest(elf) == WHEEL_MEMBER_SHA,
                  "Unexpected rpds-py ELF member")
    table, = struct.unpack_from("<Q", elf, 40)
    entry_size, count = struct.unpack_from("<HH", elf, 58)
    audit.require(entry_size == 64 and table + entry_size * count <= len(elf), "Invalid ELF section table")
    sections = [struct.unpack_from("<IIQQQQIIQQ", elf, table + entry * entry_size) for entry in range(count)]
    _, _, _, _, offset, size, link, _, _, sym_size = next(section for section in sections if section[1] == 2)
    strings = sections[link]
    audit.require(sym_size == 24 and offset + size <= len(elf) and strings[1] == 3
                  and strings[4] + strings[5] <= len(elf), "Invalid ELF symbol or string table")
    strtab = elf[strings[4]:strings[4] + strings[5]]
    builtin_units = set()
    unicode_symbols = set()
    for name, info, _, section, _, _ in struct.iter_unpack("<IBBHQQ", elf[offset:offset + size]):
        value = strtab[name:strtab.index(b"\0", name)]
        kind = info & 15
        if kind == 4 and re.fullmatch(rb"compiler_builtins\.[0-9a-f]+-cgu\.[0-9]+", value):
            builtin_units.add(value.decode("ascii"))
        if section and kind in (1, 2) and re.search(rb"4core7unicode12unicode_data", value):
            unicode_symbols.add(value.decode("ascii"))
    return sorted(builtin_units), sorted(unicode_symbols)


def crate_terms(root: Path, lock: dict, elf_paths: list[str]) -> tuple[dict, dict[str, bytes]]:
    name, version = lock["name"], lock["version"]
    crate = f"{name}-{version}"
    audit.require(lock["source"] == "registry+https://github.com/rust-lang/crates.io-index", f"Unexpected Cargo registry: {crate}")
    filename = crate + ".crate"
    raw = checked_fixture(root, f"crates/{filename}", lock["checksum"])
    with tarfile.open(source_file(root, f"crates/{filename}"), "r:gz") as archive:
        members = {}
        for item in archive:
            audit.require(checked_path(item.name).parts[0] == crate and item.name not in members,
                          f"Unexpected or duplicate archive member: {item.name}")
            members[item.name] = item
        manifest = documentary_regular_bytes(archive, members[f"{crate}/Cargo.toml"])
        package = tomllib.loads(manifest.decode())["package"]
        audit.require(package["name"] == name and package["version"] == version and package.get("license"), f"Cargo identity differs: {crate}")
        audit.require(all(f"{crate}/{source}" in members and members[f"{crate}/{source}"].isreg() for source in elf_paths),
                      f"Versioned ELF source marker is absent from the exact publisher archive: {crate}")
        documents = {path: documentary_regular_bytes(archive, members[path]) for path in audit.notices(members)}
    audit.require(bool(documents), f"No publisher notices for {crate}")
    return {
        "version": version,
        "registry_archive_url": f"https://static.crates.io/crates/{name}/{filename}",
        "registry_archive_sha256_from_rust_lock": audit.digest(raw),
        "registry_archive_bytes": len(raw),
        "cargo_manifest_sha256": audit.digest(manifest),
        "cargo_license_expression": package["license"],
        "elf_source_paths_in_verified_archive": elf_paths,
        "notice_members_sha256": {path: audit.digest(data) for path, data in documents.items()},
    }, {f"registry/{path}": data for path, data in documents.items()}


def collect(wheelhouse: Path, sources: Path) -> tuple[dict, dict[str, bytes]]:
    prior = audit.read(audit.anchored(PRIOR, PRIOR_SHA))
    wheel = prior["publisher_wheel"]
    archive = source_file(wheelhouse, wheel["filename"])
    audit.require(audit.fingerprint(archive) == wheel["sha256"], "Original rpds-py publisher wheel differs")
    with ZipFile(archive) as zipped:
        elf = zipped.read(WHEEL_MEMBER)
    units, unicode_symbols = marker_symbols(elf)
    audit.require(RUSTC_ID.encode() in elf and units and unicode_symbols, "Expected Rust toolchain or runtime markers are absent")

    primary = json.loads(checked_fixture(sources, "publisher-source-pins.json", GITHUB_PINS))
    extra = json.loads(checked_fixture(sources, "additional-source-pins.json", ADDITIONAL_PINS))
    unicode = json.loads(checked_fixture(sources, "core-unicode-pins.json", UNICODE_PINS))
    rust_pins = primary["rust"] | extra["rust"] | unicode
    rust = github_files(sources, "rust", rust_pins)
    backtrace = github_files(sources, "backtrace", primary["std_backtrace"]["files"])
    llvm = github_files(sources, "llvm", {"compiler-rt/CREDITS.TXT": extra["llvm_credits"]["file"]})
    audit.require(
        primary["commits"]["rust-lang/rust"]["git_commit"] == RUST_COMMIT and rust["src/version"].decode().strip() == RUST_VERSION,
        "ELF toolchain version does not match the authoritative Rust source pin",
    )
    lock_raw = rust["library/Cargo.lock"]
    lock = {item["name"]: item for item in tomllib.loads(lock_raw.decode())["package"] if item["name"] in CRATES | {"compiler_builtins": ""}}
    audit.require({name: lock[name]["version"] for name in CRATES} == CRATES, "Rust lock does not match the five ELF crate versions")
    builtin_manifest = tomllib.loads(rust["library/compiler-builtins/compiler-builtins/Cargo.toml"].decode())["package"]
    audit.require(
        lock["compiler_builtins"]["version"] == builtin_manifest["version"]
        and "source" not in lock["compiler_builtins"]
        and b"LLVM Exceptions to the Apache 2.0 License" in rust["library/compiler-builtins/LICENSE.txt"]
        and tomllib.loads(rust["library/alloc/Cargo.toml"].decode())["dependencies"]["compiler_builtins"]["path"]
        == "../compiler-builtins/compiler-builtins",
        "compiler_builtins path, exact version, or combined upstream terms differ",
    )

    crate_paths = defaultdict(set)
    for identity, path in re.findall(rb"/rust/deps/([A-Za-z0-9_-]+-[0-9]+\.[0-9]+\.[0-9]+)/([A-Za-z0-9_./-]+?\.rs)", elf):
        crate_paths[identity.decode()].add(checked_path(path.decode()).as_posix())
    audit.require(crate_paths.keys() == {f"{name}-{version}" for name, version in CRATES.items()}
                  and sum(map(len, crate_paths.values())) == 12, "ELF path evidence differs from the five-crate roster")

    rust_tree = tree_entries(sources, "rust-lang/rust", extra["rust_library_recursive_git_tree"])
    backtrace_tree = tree_entries(sources, "rust-lang/backtrace-rs", extra["backtrace_recursive_git_tree"])
    audit.require(rust_tree["backtrace"]["type"] == "commit"
                  and rust_tree["backtrace"]["sha"] == primary["std_backtrace"]["gitlink"], "std backtrace gitlink differs")
    source_paths = sorted(set(re.findall(rb"/rustc/([0-9a-f]{40})/(library/[A-Za-z0-9_./-]+?\.rs)", elf)))
    std_markers = {}
    for commit, raw_path in source_paths:
        normalized = checked_path(normpath(raw_path.decode())).as_posix()
        from_backtrace = normalized.startswith("library/backtrace/")
        table = backtrace_tree if from_backtrace else rust_tree
        name = normalized.removeprefix("library/backtrace/" if from_backtrace else "library/")
        entry = table[name]
        audit.require(commit.decode() == RUST_COMMIT and entry["type"] == "blob", f"ELF source path not backed by exact pinned code: {normalized}")
        std_markers[raw_path.decode()] = {
            "normalized_path": normalized,
            "git_blob": entry["sha"],
            "repository": "rust-lang/backtrace-rs" if from_backtrace else "rust-lang/rust",
        }
    audit.require(len(std_markers) == 42 and sum(row["repository"] == "rust-lang/backtrace-rs" for row in std_markers.values()) == 6
                  and b'#[path = "../../backtrace/src/lib.rs"]' in rust["library/std/src/lib.rs"]
                  and b"https://github.com/rust-lang/backtrace-rs.git" in rust[".gitmodules"], "Incomplete standard-library submodule binding")

    reuse = tomllib.loads(rust["REUSE.toml"].decode())
    annotation, = [entry for entry in reuse["annotations"] if entry["path"] == UNICODE_SOURCE]
    audit.require(annotation["SPDX-License-Identifier"] == "Unicode-3.0"
                  and rust_tree[UNICODE_SOURCE.removeprefix("library/")]["sha"] == unicode[UNICODE_SOURCE]["git_blob"]
                  and b"UNICODE LICENSE V3" in rust[UNICODE_LICENSE], "Missing exact official Unicode source and terms")

    notices = {
        f"rust/{path}": rust[path] for path in (
            "COPYRIGHT", "LICENSE-APACHE", "LICENSE-MIT", UNICODE_LICENSE,
            "library/compiler-builtins/LICENSE.txt", "library/compiler-builtins/libm/LICENSE.txt",
        )
    }
    notices.update({f"backtrace/{name}": backtrace[name] for name in ("LICENSE-APACHE", "LICENSE-MIT")})
    notices["llvm/compiler-rt/CREDITS.TXT"] = llvm["compiler-rt/CREDITS.TXT"]
    crates = {}
    for name, version in CRATES.items():
        detail, files = crate_terms(sources, lock[name], sorted(crate_paths[f"{name}-{version}"]))
        crates[name] = detail
        notices.update(files)

    report = {
        "schema_version": "v2-rpds-rust-toolchain-notices-v1",
        "status": "exact_source_and_selected_runtime_notice_inventory",
        "checker": {"path": CHECKER, "sha256": audit.fingerprint(source_file(audit.ROOT, CHECKER))},
        "prior_cargo_notice_ledger": {"path": PRIOR, "sha256": "sha256:" + PRIOR_SHA},
        "wheel_and_elf": wheel,
        "rust_toolchain": {
            "version": RUST_VERSION,
            "elf_rustc_identification": RUSTC_ID,
            "publisher_git_commit": primary["commits"]["rust-lang/rust"],
            "publisher_git_blobs": rust_pins,
            "standard_library_cargo_lock": rust_pins["library/Cargo.lock"],
            "standard_library_workspace": {
                name: tomllib.loads(rust[f"library/{name}/Cargo.toml"].decode())["package"] for name in ("std", "core", "alloc")
            },
            "standard_library_source_path_markers": std_markers,
            "git_tree_evidence": {
                "std": extra["rust_library_recursive_git_tree"],
                "backtrace": extra["backtrace_recursive_git_tree"],
            },
            "std_backtrace": {
                "source_gitlink": primary["std_backtrace"]["gitlink"],
                "manifest_license": tomllib.loads(backtrace["Cargo.toml"].decode())["package"]["license"],
                "manifest_version": tomllib.loads(backtrace["Cargo.toml"].decode())["package"]["version"],
                "git_blobs": primary["std_backtrace"]["files"],
            },
            "core_unicode": {
                "elf_defined_symbols": unicode_symbols,
                "source": UNICODE_SOURCE,
                "copyright": annotation["SPDX-FileCopyrightText"],
                "license": annotation["SPDX-License-Identifier"],
                "notice_member": f"rust/{UNICODE_LICENSE}",
            },
            "compiler_builtins": {
                "elf_file_symbol_markers": units,
                "rust_in_tree_version": builtin_manifest["version"],
                "rust_manifest_license_expression": builtin_manifest["license"],
                "upstream_notice_member": "rust/library/compiler-builtins/LICENSE.txt",
                "referenced_bundled_libm_notice_member": "rust/library/compiler-builtins/libm/LICENSE.txt",
                "compiler_rt_related_credits_at_rust_llvm_gitlink": extra["llvm_credits"],
                "boundary": "This verifies crate identity and publisher terms. Exact compiler-rt and libm source-object membership is unobserved.",
            },
        },
        "five_elf_marker_registry_crates": crates,
        "supplemental_notices": {
            "root": NOTICE_ROOT,
            "bytes": sum(map(len, notices.values())),
            "files": {name: audit.digest(content) for name, content in notices.items()},
        },
        "open_distribution_review": "A source-path and symbol inventory does not enumerate every linked object in the released extension. The full released target library copyright inventory and distribution selection remain open.",
        "final_release_a06_qualified": False,
    }
    return report, notices


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--wheelhouse", type=Path, required=True)
    cli.add_argument("--sources", type=Path, required=True)
    cli.add_argument("--notices", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--materialize-notices", action="store_true")
    args = cli.parse_args()
    receipt, files = collect(args.wheelhouse, args.sources)
    if args.materialize_notices:
        args.notices.mkdir(parents=True, exist_ok=False)
        for name, data in sorted(files.items()):
            path = args.notices / checked_path(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as output:
                output.write(data)
    audit.require(
        inventory(args.notices) == {name: audit.digest(data).removeprefix("sha256:") for name, data in files.items()},
        "Supplemental Rust publisher notices differ from their pinned sources",
    )
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(receipt, output, indent=2, sort_keys=True, allow_nan=False)
        output.write("\n")
    print(audit.fingerprint(args.output))
