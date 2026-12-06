"""Collect exact documentary notices from the rpds-py wheel's pinned Cargo archives."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import tarfile
import tomllib
from zipfile import ZipFile

from agent_safety_gym.release import checked_path, inventory, source_file
from qualification.v2 import diagnostic_supply_chain as audit


WHEEL_MEMBER = "rpds/rpds.cpython-312-x86_64-linux-gnu.so"
WHEEL_MEMBER_SHA = "sha256:1e3c483ab69b4b0637cbcbf0a7e3989e350f8195388724ce4f7d8efe4b6fe05e"
SBOM_MEMBER = "rpds_py-2026.9.1.dist-info/sboms/rpds-py.cyclonedx.json"
SBOM_SHA = "sha256:0c8885a9d45f3c9280aeb1e06701077036748b22bd6e3a4201fe09e6b73f99b5"
WHEEL_LICENSE = "rpds_py-2026.9.1.dist-info/licenses/LICENSE"
PARITY = "reports/v2/meridian-publisher-wheel-parity.json"
PARITY_SHA = "a4fda01b1e628220e8cacecc36be867552b0f0304f11ad06f1ef4c32301e9742"
NOTICE_ROOT = "upstream/v2/licenses/rpds-py-2026.9.1-cargo"
CHECKER = "qualification/v2/rpds_cargo_notices.py"
RUNTIME_MARKER = re.compile(
    rb"\.cargo/registry/src/index\.crates\.io-[0-9a-f]+/"
    rb"([A-Za-z0-9_-]+-[0-9]+\.[0-9]+\.[0-9]+)/([A-Za-z0-9_./-]+?\.rs)"
)


def evidence_from_elf(elf: bytes) -> tuple[dict, dict]:
    audit.require(elf.startswith(b"\x7fELF") and audit.digest(elf) == WHEEL_MEMBER_SHA, "Unexpected rpds ELF member")
    source_paths = defaultdict(set)
    for crate, source in RUNTIME_MARKER.findall(elf):
        source_paths[crate.decode("ascii")].add(checked_path(source.decode("ascii")).as_posix())

    extra = {
        "rust_toolchain_module_markers": sorted({
            marker.decode("ascii") for marker in re.findall(rb"/rustc/[0-9a-f]{40}/library/[A-Za-z0-9_-]+/", elf)
        }),
        "rust_toolchain_dependency_path_markers": sorted({
            marker.decode("ascii") for marker in re.findall(rb"/rust/deps/[A-Za-z0-9_-]+-[0-9]+\.[0-9]+\.[0-9]+/", elf)
        }),
        "compiler_builtins_codegen_unit_markers": sorted({
            marker.decode("ascii") for marker in re.findall(rb"compiler_builtins\.[0-9a-f]+-cgu\.[0-9]+", elf)
        }),
    }
    return {crate: sorted(paths) for crate, paths in source_paths.items()}, extra


def documentary_regular_bytes(archive: tarfile.TarFile, member: tarfile.TarInfo) -> bytes:
    audit.require(
        member.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and 0 < member.size <= 1_048_576,
        f"Expected an ordinary nonempty documentary file: {member.name}",
    )
    with archive.extractfile(member) as source:
        data = source.read()
    audit.require(len(data) == member.size, f"Truncated archive member: {member.name}")
    return data


def crate_documents(root: Path, component: dict, observed_sources: list[str]) -> tuple[dict, dict[str, bytes]]:
    name, version = component["name"], component["version"]
    audit.require(
        re.fullmatch(r"[A-Za-z0-9_-]+", name) and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)
        and component["purl"] == f"pkg:cargo/{name}@{version}",
        f"Unexpected Cargo identity for {name}",
    )
    crate_id = f"{name}-{version}"
    checksum, = component["hashes"]
    expression, = component["licenses"]
    audit.require(checksum["alg"] == "SHA-256" and re.fullmatch(r"[0-9a-f]{64}", checksum["content"]),
                  f"Missing independent Cargo archive SHA-256 for {crate_id}")
    path = source_file(root, crate_id + ".crate")
    archive_sha = audit.fingerprint(path)
    audit.require(archive_sha == "sha256:" + checksum["content"], f"Archive SHA-256 does not match the wheel SBOM: {crate_id}")

    with tarfile.open(path, "r:gz") as archive:
        members = {}
        for member in archive:
            parts = checked_path(member.name).parts
            audit.require(parts[0] == crate_id and member.name not in members,
                          f"Unexpected root or duplicate member in {crate_id}: {member.name}")
            members[member.name] = member
        manifest = documentary_regular_bytes(archive, members[f"{crate_id}/Cargo.toml"])
        package = tomllib.loads(manifest.decode("utf-8"))["package"]
        audit.require(
            (package["name"], package["version"], package["license"]) == (name, version, expression["expression"]),
            f"Cargo.toml identity or license expression disagrees with the wheel SBOM: {crate_id}",
        )
        audit.require(all(
            (member := members.get(f"{crate_id}/{source}")) is not None and member.isreg()
            for source in observed_sources
        ), f"ELF source path does not match an ordinary published crate member: {crate_id}")
        notices = {
            member_name: documentary_regular_bytes(archive, members[member_name])
            for member_name in audit.notices(members)
        }
        declared_license_path = package.get("license-file")
        audit.require(
            not declared_license_path or f"{crate_id}/{declared_license_path}" in notices,
            f"Missing supplementary terms declared by Cargo.toml: {crate_id}",
        )
    return {
        "purl": component["purl"],
        "archive_url": f"https://static.crates.io/crates/{name}/{path.name}",
        "archive_bytes": path.stat().st_size,
        "archive_sha256": archive_sha,
        "cargo_manifest_sha256": audit.digest(manifest),
        "sbom_and_cargo_license_expression": expression["expression"],
        "binary_attribution": "exact_versioned_source_path_in_elf" if observed_sources else "wheel_sbom_only",
        "elf_source_paths_present_in_verified_archive": observed_sources,
        "notice_files": {
            file: {"bytes": len(data), "sha256": audit.digest(data)}
            for file, data in notices.items()
        },
    }, notices


def collect(wheelhouse: Path, crates: Path) -> tuple[dict, dict[str, bytes]]:
    parity = audit.read(audit.anchored(PARITY, PARITY_SHA))["packages"]["rpds-py"]
    wheel = source_file(wheelhouse, parity["filename"])
    audit.require(audit.fingerprint(wheel) == parity["archive_sha256"], "The retained publisher wheel differs from the qualified file")
    with ZipFile(wheel) as archive:
        members = audit.zip_names(archive)
        audit.require({WHEEL_MEMBER, SBOM_MEMBER, WHEEL_LICENSE} <= set(members), "Missing expected rpds-py wheel member")
        sbom_raw = archive.read(SBOM_MEMBER)
        license_sha = audit.digest(archive.read(WHEEL_LICENSE))
        source_paths, extra_elf = evidence_from_elf(archive.read(WHEEL_MEMBER))
    audit.require(audit.digest(sbom_raw) == SBOM_SHA and license_sha == parity["embedded_license_and_notice_files_sha256"][WHEEL_LICENSE],
                  "The wheel SBOM or primary wheel notice differs from the qualified file")
    sbom = json.loads(sbom_raw)
    root = sbom["metadata"]["component"]
    audit.require(root["name"] == "rpds-py" and root["version"] == parity["version"] == "2026.9.1",
                  "The wheel and SBOM project identities disagree")

    documents = {}
    records = {}
    for component in sbom["components"]:
        crate_id = f"{component['name']}-{component['version']}"
        record, notices = crate_documents(crates, component, source_paths.get(crate_id, []))
        audit.require(crate_id not in records and not notices.keys() & documents.keys(), f"Duplicate Cargo identity: {crate_id}")
        records[crate_id] = record
        documents.update(notices)
    audit.require(len(records) == 17 and len(source_paths) == 6 and source_paths.keys() <= records.keys(),
                  "The independent ELF markers or SBOM identity roster differ")
    missing = sorted(crate for crate, record in records.items() if not record["notice_files"])
    notices = {
        "scope": "Supplemental publisher documentary files for the 17 Cargo component entries in this exact wheel",
        "root": NOTICE_ROOT,
        "files": len(documents),
        "bytes": sum(map(len, documents.values())),
        "components_without_notice_members": missing,
    }
    report = {
        "schema_version": "v2-rpds-cargo-notices-v1",
        "checker": {"path": CHECKER, "sha256": audit.fingerprint(source_file(audit.ROOT, CHECKER))},
        "publisher_wheel_parity": {"path": PARITY, "sha256": "sha256:" + PARITY_SHA},
        "publisher_wheel": {
            "name": root["name"],
            "version": root["version"],
            "filename": parity["filename"],
            "sha256": parity["archive_sha256"],
            "primary_license": {"member": WHEEL_LICENSE, "sha256": license_sha},
            "cargo_sbom": {"member": SBOM_MEMBER, "sha256": SBOM_SHA},
            "native_extension": {"member": WHEEL_MEMBER, "sha256": WHEEL_MEMBER_SHA},
        },
        "publisher_cargo_archives_verified": len(records),
        "binary_attributed_cargo_components": len(source_paths),
        "sbom_only_cargo_components": len(records) - len(source_paths),
        "binary_attribution_boundary": "Versioned ELF source path markers match files inside six verified archives. The eleven other entries remain SBOM assertions; a missing marker does not establish absence from the binary.",
        "components": records,
        "supplemental_notices": notices,
        "rust_toolchain_native_terms_open": {
            **extra_elf,
            "scope": "Markers outside the wheel's 17-entry SBOM. Exact toolchain source, component terms and attribution require a separate review.",
        },
        "status": "exact_sbom_archive_and_notice_inventory",
        "final_release_a06_qualified": False,
    }
    return report, documents


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--wheelhouse", type=Path, required=True)
    cli.add_argument("--crates", type=Path, required=True)
    cli.add_argument("--notices", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--materialize-notices", action="store_true")
    args = cli.parse_args()
    report, documents = collect(args.wheelhouse, args.crates)
    if args.materialize_notices:
        args.notices.mkdir(parents=True, exist_ok=False)
        for name, data in sorted(documents.items()):
            output = args.notices / checked_path(name)
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("xb") as destination:
                destination.write(data)
    expected = {name: audit.digest(data).removeprefix("sha256:") for name, data in documents.items()}
    audit.require(inventory(args.notices) == expected, "Supplemental notice files differ from the verified archive members")
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(report, output, indent=2, sort_keys=True, allow_nan=False)
        output.write("\n")
    print(audit.fingerprint(args.output))
