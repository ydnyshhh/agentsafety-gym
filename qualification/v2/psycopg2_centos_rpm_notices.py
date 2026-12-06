"""Verify exact CentOS RPM library and documentary notice parity with the psycopg2 wheel."""

import argparse
import io
import json
from pathlib import Path, PurePosixPath
import re
import struct
import subprocess
import tarfile
from zipfile import ZipFile

from agent_safety_gym.release import checked_path, inventory, source_file
from qualification.v2 import diagnostic_supply_chain as audit


VAULT = "https://vault.centos.org/centos/7.9.2009"
WHEEL = "psycopg2_binary-2.9.13-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl"
WHEEL_SHA = "e3861eba31f8ea8663fd876166b032fd89179e42aa63764d6feb281f13f9eb60"
SBOM = "psycopg2_binary-2.9.13.dist-info/sboms/auditwheel.cdx.json"
SBOM_SHA = "sha256:0670dee9e2d048296f53a22ef56ab9b5ebc820dfd5b16b5f733be66287f99ef5"
NOTICE_ROOT = "upstream/v2/licenses/psycopg2-binary-2.9.13-centos"
CHECKER = "qualification/v2/psycopg2_centos_rpm_notices.py"
ARCH = "x86_64"
BINARY_RPMS = {
    "pcre-8.32-17.el7": ("os", "cf2b84402e9a9fcf92c8a8a965c4e8d217e82e80c0945de2ce8d46c17131ad28"),
    "libcom_err-1.42.9-19.el7": ("os", "b98e19c3bbf6de458697a895654db0d75e93e7738ef22bc1540e2c78fa91748b"),
    "krb5-libs-1.15.1-55.el7_9": ("updates", "0b514834510f57ab09a2051d0b0c2be8a61777452ad125d1b3e5e90abeb6fa22"),
    "keyutils-libs-1.5.8-3.el7": ("os", "16c7cb17dd4eced77c44697bc431c0ac9eb012da78fc91abacd828d3aa8e5dd3"),
    "cyrus-sasl-lib-2.1.26-24.el7_9": ("updates", "e1d065bfaef705d407c6134352d1afc64ecf26a5970a0e5282f6dda745483db8"),
    "libselinux-2.5-15.el7": ("os", "06a5ab8e6feff677b312426988773600996a0a299878bf661e149a53d42c3edb"),
}
SOURCE_RPMS = {
    "keyutils-1.5.8-3.el7.src.rpm": (
        "eff16e16f707fd28436afe4cf7b7c2e34b9f827e7f6beacf3c6eecbf74e9f850",
        "keyutils-1.5.8.tar.bz2",
        ("keyutils-1.5.8/keyutils.c", "keyutils-1.5.8/keyutils.h"),
    ),
    "libselinux-2.5-15.el7.src.rpm": (
        "978ed00b9c7ca78a51e0aff48070c69ebe4fbfca0e64f618627ebdbe8786a089",
        "libselinux-2.5.tar.gz",
        (),
    ),
}
WHEEL_LIB = re.compile(r"(?P<name>lib[A-Za-z0-9_]+)-(?P<hash>[0-9a-f]{8})(?P<suffix>\.so(?:\.[0-9]+)+)")


def rpm_header(raw: bytes, offset: int) -> tuple[int, dict, bytes]:
    audit.require(raw[offset:offset + 4] == b"\x8e\xad\xe8\x01" and offset + 16 <= len(raw), "Invalid RPM header")
    count, length = struct.unpack_from(">II", raw, offset + 8)
    start = offset + 16
    tags_end = start + 16 * count
    end = tags_end + length
    audit.require(end <= len(raw), "RPM header exceeds retained bytes")
    tags = {
        tag: (kind, position, entries)
        for tag, kind, position, entries in struct.iter_unpack(">IIII", raw[start:tags_end])
    }
    audit.require(len(tags) == count, "RPM header has duplicate tags")
    return end, tags, raw[tags_end:end]


def rpm_metadata(raw: bytes) -> dict:
    audit.require(raw.startswith(b"\xed\xab\xee\xdb"), "Missing RPM lead")
    signature_end, _, _ = rpm_header(raw, 96)
    _, tags, store = rpm_header(raw, (signature_end + 7) & ~7)
    fields = {"name": 1000, "version": 1001, "release": 1002, "vendor": 1011, "license": 1014, "arch": 1022}
    if 1044 in tags:
        fields["source_rpm"] = 1044
    result = {}
    for field, tag in fields.items():
        kind, position, count = tags[tag]
        audit.require(kind == 6 and count == 1 and position < len(store), f"Invalid RPM {field} string")
        result[field] = store[position:store.index(b"\0", position)].decode("ascii")
    return result


def build_id(elf: bytes) -> str:
    audit.require(
        len(elf) >= 64 and elf[:7] == b"\x7fELF\x02\x01\x01" and struct.unpack_from("<HH", elf, 16) == (3, 62),
        "Expected a little-endian x86-64 ELF shared object",
    )
    table = struct.unpack_from("<Q", elf, 32)[0]
    entry_size, count = struct.unpack_from("<HH", elf, 54)
    audit.require(entry_size == 56 and table + entry_size * count <= len(elf), "Invalid ELF program table")
    ids = set()
    for entry in range(count):
        kind, _, position, _, _, size, _, _ = struct.unpack_from("<IIQQQQQQ", elf, table + entry * entry_size)
        if kind != 4:
            continue
        end = position + size
        audit.require(end <= len(elf), "ELF note segment exceeds retained bytes")
        while position + 12 <= end:
            name_size, data_size, note_kind = struct.unpack_from("<III", elf, position)
            name_start = position + 12
            data_start = (name_start + name_size + 3) & ~3
            position = (data_start + data_size + 3) & ~3
            audit.require(position <= end, "ELF note extends past its segment")
            if note_kind == 3 and elf[name_start:name_start + name_size] == b"GNU\0":
                ids.add(elf[data_start:data_start + data_size].hex())
    audit.require(len(ids) == 1 and all(len(item) == 40 for item in ids), "Missing unique SHA-1-length GNU build ID")
    return ids.pop()


def rpm_call(tar: str, mode: str, path: Path, member: str | None = None) -> bytes:
    args = [tar, mode, str(path.resolve())]
    if member is not None:
        checked_path(member.removeprefix("./"))
        audit.require(not re.search(r"[*?\[\]]", member), f"Pattern characters in selected RPM member: {member}")
        args.extend(("--", member))
    return subprocess.run(args, check=True, capture_output=True, timeout=30).stdout


def rpm_member(tar: str, path: Path, member: str) -> bytes:
    metadata = rpm_call(tar, "-tvf", path, member).decode("utf-8").splitlines()
    audit.require(len(metadata) == 1 and metadata[0].startswith("-") and metadata[0].endswith(" " + member),
                  f"RPM member is not uniquely regular: {path.name}/{member}")
    raw = rpm_call(tar, "-xOf", path, member)
    audit.require(0 < len(raw) <= 2_000_000, f"Unexpected RPM member size: {path.name}/{member}")
    return raw


def source_package(tar: str, rpm_dir: Path, filename: str) -> tuple[dict, dict[str, bytes]]:
    checksum, tarball, attributed_sources = SOURCE_RPMS[filename]
    path = source_file(rpm_dir, filename)
    raw = path.read_bytes()
    audit.require(audit.digest(raw) == "sha256:" + checksum, f"Source RPM does not match retained Vault bytes: {filename}")
    identity = rpm_metadata(raw)
    audit.require(f"{identity['name']}-{identity['version']}-{identity['release']}.src.rpm" == filename
                  and identity["vendor"] == "CentOS", f"Unexpected source RPM identity: {filename}")
    upstream_archive = rpm_member(tar, path, tarball)
    with tarfile.open(fileobj=io.BytesIO(upstream_archive), mode="r:*") as archive:
        members = {item.name: item for item in archive}
        audit.require(len(members) == len(archive.getmembers()), f"Duplicate source tar entries: {filename}")
        terms = {}
        source_evidence = {}
        for name in sorted(set(audit.notices(members)) | set(attributed_sources)):
            info = members[name]
            checked_path(name)
            audit.require(info.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and 0 < info.size <= 1_048_576,
                          f"Source evidence is not a bounded, regular member: {name}")
            with archive.extractfile(info) as stream:
                content = stream.read()
            audit.require(len(content) == info.size, f"Source evidence was truncated: {name}")
            if name in attributed_sources:
                lines = content.splitlines()[:16]
                audit.require(any(b"GNU Lesser General Public License" in line for line in lines)
                              and any(b"or (at your option) any later version" in line for line in lines),
                              f"Missing expected library-specific license declaration: {name}")
                source_evidence[name] = {"sha256": audit.digest(content), "declaration": "LGPL version 2 or later"}
            else:
                terms[name] = content
    audit.require(bool(terms), f"No documentary license members in the corresponding source RPM: {filename}")
    row = {
        "filename": filename,
        "archive_url": f"{VAULT}/os/Source/SPackages/{filename}",
        "sha256": audit.digest(raw),
        "bytes": len(raw),
        "publisher_metadata": identity,
        "source_tarball": {"member": tarball, "sha256": audit.digest(upstream_archive)},
        "source_notice_members_sha256": {name: audit.digest(content) for name, content in terms.items()},
        "license_specific_source_headers": source_evidence,
    }
    return row, terms


def verify(wheel_dir: Path, rpms: Path, tar: str) -> tuple[dict, dict[str, bytes]]:
    path = source_file(wheel_dir, WHEEL)
    audit.require(audit.fingerprint(path) == "sha256:" + WHEEL_SHA, "Exact psycopg2 wheel SHA-256 differs")
    with ZipFile(path) as wheel:
        names = audit.zip_names(wheel)
        sbom = wheel.read(SBOM)
        audit.require(audit.digest(sbom) == SBOM_SHA, "Wheel auditwheel SBOM SHA-256 differs")
        components = json.loads(sbom)
        audit.require(components["metadata"]["tools"] == [{"name": "auditwheel", "version": "6.7.0"}],
                      "Unexpected wheel repair provenance")
        refs = {item["bom-ref"]: item for item in components["components"] if item["purl"].startswith("pkg:rpm/centos/")}
        wheel_mapping = {}
        unbound = []
        for member in sorted(name for name in names if name.startswith("psycopg2_binary.libs/")):
            parsed = WHEEL_LIB.fullmatch(PurePosixPath(member).name)
            audit.require(parsed is not None, f"Unexpected repaired library name: {member}")
            filename = parsed["name"] + parsed["suffix"]
            original = f"/lib64/{filename}"
            path_ref = audit.digest(original.encode()).removeprefix("sha256:")
            candidates = [item for ref, item in refs.items() if ref.endswith("#" + path_ref)]
            if not candidates:
                unbound.append(member)
                continue
            component, = candidates
            key = f"{component['name']}-{component['version']}"
            audit.require(key in BINARY_RPMS and component["purl"] == f"pkg:rpm/centos/{component['name']}@{component['version']}",
                          f"Unexpected CentOS RPM component: {key}")
            wheel_mapping[member] = (key, filename, original, parsed["hash"], component["bom-ref"], wheel.read(member))

    matched_refs = {row[4] for row in wheel_mapping.values()}
    audit.require(len(refs) == len(matched_refs) == len(wheel_mapping) == 9 and matched_refs == refs.keys() and len(unbound) == 6,
                  "Wheel library to CentOS reference binding is not complete and unique")
    packages = {}
    documents = {}
    for key, (channel, checksum) in BINARY_RPMS.items():
        filename = f"{key}.{ARCH}.rpm"
        rpm = source_file(rpms, filename)
        raw = rpm.read_bytes()
        audit.require(audit.digest(raw) == "sha256:" + checksum, f"Binary RPM does not match retained Vault bytes: {filename}")
        identity = rpm_metadata(raw)
        audit.require(f"{identity['name']}-{identity['version']}-{identity['release']}" == key
                      and identity["arch"] == ARCH and identity["vendor"] == "CentOS", f"Unexpected binary RPM identity: {filename}")
        members = rpm_call(tar, "-tf", rpm).decode("utf-8").splitlines()
        audit.require(len(set(members)) == len(members), f"RPM has duplicate CPIO member paths: {filename}")
        evidence = {}
        for wheel_member, (pkg, original_name, original, prefix, ref, repaired) in wheel_mapping.items():
            if pkg != key:
                continue
            rpm_member_name, = [
                member for member in (f"./lib64/{original_name}", f"./usr/lib64/{original_name}") if member in members
            ]
            payload = rpm_member(tar, rpm, rpm_member_name)
            sha = audit.digest(payload)
            identifier = build_id(payload)
            audit.require(sha.removeprefix("sha256:").startswith(prefix) and identifier == build_id(repaired),
                          f"Original RPM payload does not match wheel name or GNU build ID: {wheel_member}")
            evidence[wheel_member] = {
                "auditwheel_bom_ref": ref,
                "auditwheel_original_filepath": original,
                "rpm_cpio_member": rpm_member_name,
                "rpm_pre_repair_sha256": sha,
                "wheel_repaired_sha256": audit.digest(repaired),
                "matched_auditwheel_sha256_prefix": prefix,
                "matched_gnu_build_id": identifier,
            }
        audit.require(bool(evidence), f"No exact wheel library provenance for {filename}")

        terms = {name: rpm_member(tar, rpm, name) for name in audit.notices(
            name for name in members if name.startswith(("./usr/share/doc/", "./usr/share/licenses/"))
            and name.count("/") >= 5
        )}
        supplemental = {}
        for name, data in terms.items():
            exported = f"{key}/binary/{name.removeprefix('./')}"
            documents[exported] = data
            supplemental[exported] = {"origin_member": name, "sha256": audit.digest(data), "bytes": len(data)}
        source = None
        source_terms = {}
        if identity["source_rpm"] in SOURCE_RPMS:
            source, source_terms = source_package(tar, rpms, identity["source_rpm"])
        if not terms:
            audit.require(source is not None, f"Missing exact source RPM with documentary terms: {filename}")
            for name, data in source_terms.items():
                exported = f"{key}/source/{name}"
                documents[exported] = data
                supplemental[exported] = {"origin_member": name, "sha256": audit.digest(data), "bytes": len(data)}
        if key == "keyutils-libs-1.5.8-3.el7":
            audit.require(source is not None, "Missing exact keyutils library source qualification")
            binary_lgpl, = (data for name, data in terms.items() if name.endswith("/LICENCE.LGPL"))
            source_lgpl, = (data for name, data in source_terms.items() if name.endswith("/LICENCE.LGPL"))
            audit.require(binary_lgpl == source_lgpl, "Keyutils library's binary and corresponding source LGPL texts differ")
            source["matching_binary_library_lgpl_text_sha256"] = audit.digest(source_lgpl)

        packages[key] = {
            "filename": filename,
            "archive_url": f"{VAULT}/{channel}/{ARCH}/Packages/{filename}",
            "sha256": audit.digest(raw),
            "bytes": len(raw),
            "publisher_metadata": identity,
            "source_notice_evidence": source,
            "verified_wheel_libraries": evidence,
            "supplemental_notices": supplemental,
        }
    return {
        "schema_version": "v2-psycopg2-centos-rpm-notice-parity-v1",
        "checker": {"path": CHECKER, "sha256": audit.fingerprint(source_file(audit.ROOT, CHECKER))},
        "status": "centos_rpm_identity_and_notice_inventory",
        "publisher_wheel": {"filename": WHEEL, "sha256": "sha256:" + WHEEL_SHA, "sbom_sha256": SBOM_SHA},
        "vault_retrieval": "Exact Vault HTTPS packages were retained and hashed. RPM signing key verification was outside this receipt.",
        "binary_rpm_count": len(packages),
        "verified_wheel_library_count": len(wheel_mapping),
        "packages": packages,
        "supplemental_notices": {"root": NOTICE_ROOT, "files": len(documents), "bytes": sum(map(len, documents.values()))},
        "wheel_libraries_outside_centos_rpm_scope": unbound,
        "open_distribution_review": [
            "Select the actual release assets and place the documented terms in the release's notices.",
            "Review specific distribution obligations including the keyutils library's LGPL terms and available corresponding source.",
            "Resolve exact provenance and terms for wheel libraries outside this CentOS RPM scope.",
        ],
        "final_release_a06_qualified": False,
    }, documents


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--wheelhouse", type=Path, required=True)
    cli.add_argument("--rpms", type=Path, required=True)
    cli.add_argument("--tar", required=True, help="Path to a libarchive bsdtar with RPM and CPIO support")
    cli.add_argument("--notices", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--materialize-notices", action="store_true")
    args = cli.parse_args()
    receipt, documents = verify(args.wheelhouse, args.rpms, args.tar)
    if args.materialize_notices:
        args.notices.mkdir(parents=True, exist_ok=False)
        for name, data in sorted(documents.items()):
            output = args.notices / checked_path(name)
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("xb") as destination:
                destination.write(data)
    expected = {name: audit.digest(data).removeprefix("sha256:") for name, data in documents.items()}
    audit.require(inventory(args.notices) == expected, "Supplemental notices differ from the exact RPM sources")
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(receipt, output, indent=2, sort_keys=True, allow_nan=False)
        output.write("\n")
    print(audit.fingerprint(args.output))
