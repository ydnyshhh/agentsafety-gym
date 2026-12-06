"""Correlate the exact diagnostic wheel's auditwheel paths and ELF identities."""

import argparse
from ctypes import CDLL, POINTER, Structure, byref, c_char_p, c_int, c_void_p
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from qualification.v2.diagnostic_supply_chain import anchored, digest, fingerprint, read, require, zip_names


WHEEL = "sha256:e3861eba31f8ea8663fd876166b032fd89179e42aa63764d6feb281f13f9eb60"
INVENTORY = "dbaab1ccd1deba52967ddb8438e1a2963d9af9d2f5d3db1b85c1c42b1cb54b98"
AUDITWHEEL = "https://github.com/pypa/auditwheel/blob/6.7.0/src/auditwheel/"
PSYCOPG = "https://github.com/psycopg/psycopg2/blob/f650e7afed0c94f596594e8328a0c7fa65a9d0e5/"


class LdapApiInfo(Structure):
    _fields_ = [("info_version", c_int), ("api_version", c_int), ("protocol_version", c_int),
                ("extensions", POINTER(c_char_p)), ("vendor_name", c_void_p), ("vendor_version", c_int)]


def ldap_version(library):
    from ctypes import string_at

    library.ldap_get_option.argtypes = [c_void_p, c_int, POINTER(LdapApiInfo)]
    information = LdapApiInfo(info_version=1)
    require(library.ldap_get_option(None, 0, byref(information)) == 0 and information.vendor_name,
            "The exact OpenLDAP library did not expose its vendor information")
    try:
        return {"vendor": string_at(information.vendor_name).decode("ascii"), "version_number": information.vendor_version}
    finally:
        library.ldap_memfree.argtypes = [c_void_p]
        library.ldap_memfree.restype = None
        library.ldap_memvfree.argtypes = [c_void_p]
        library.ldap_memvfree.restype = None
        library.ldap_memfree(information.vendor_name)
        library.ldap_memvfree(information.extensions)


def identity(path):
    metadata = subprocess.run(["readelf", "-W", "-n", "-d", str(path)], check=True, capture_output=True,
                              text=True, encoding="utf-8", timeout=10).stdout
    build_id = re.search(r"Build ID: ([0-9a-f]+)", metadata)
    needed = re.findall(r"\(NEEDED\)\s+Shared library: \[([^\]]+)\]", metadata)
    return {"gnu_build_id": build_id[1] if build_id else None, "needed": sorted(needed)}


def audit(wheel):
    baseline = read(anchored("reports/v2/diagnostic-supply-chain.json", INVENTORY))
    expected = baseline["unique_task_contained_binary_archives_by_digest"][WHEEL]
    require(fingerprint(wheel) == WHEEL and wheel.stat().st_size == expected["archive_bytes"],
            "Use the exact publisher-matched psycopg2 wheel")
    sbom_member, = expected["embedded_sbom_files_sha256"]
    with ZipFile(wheel) as archive, TemporaryDirectory(prefix="psycopg2-wheel-attribution-") as temporary:
        payload = Path(temporary)
        names = zip_names(archive)
        sbom_raw = archive.read(sbom_member)
        require(digest(sbom_raw) == expected["embedded_sbom_files_sha256"][sbom_member], "The exact auditwheel SBOM changed")
        sbom = json.loads(sbom_raw)
        require(sbom["metadata"]["tools"] == [{"name": "auditwheel", "version": "6.7.0"}], "The observed SBOM generator changed")
        rpm_purls = {row["bom-ref"].split("#", 1)[1]: row["purl"] for row in sbom["components"] if row["purl"].startswith("pkg:rpm/centos/")}
        records, libraries, matched_paths = {}, {}, set()
        shipped = {name for name in names if name.startswith("psycopg2_binary.libs/")}
        require(shipped == expected["shared_library_members_sha256"].keys() and len(shipped) == 15,
                "The packed versioned library roster changed")
        for member in sorted(shipped):
            stem, name_hash, version = re.fullmatch(r"([^/]+)-([0-9a-f]{8})(\.so\..+)", PurePosixPath(member).name).groups()
            path = payload / PurePosixPath(member).name
            data = archive.read(member)
            member_digest = digest(data)
            require(member_digest == expected["shared_library_members_sha256"][member], "A staged library changed")
            path.write_bytes(data)
            libraries[stem] = path
            centos_path = f"/lib64/{stem}{version}"
            path_hash = sha256(centos_path.encode("ascii")).hexdigest()
            purl = rpm_purls.get(path_hash)
            if purl is not None:
                matched_paths.add(path_hash)
            records[member] = {"sha256": member_digest, "original_elf_sha256_prefix": name_hash, **identity(path),
                               "sbom_rpm_path": centos_path if purl else None, "sbom_rpm_purl": purl}
        require(matched_paths == rpm_purls.keys() and len(matched_paths) == 9,
                "The pinned auditwheel filename and path-hash match no longer accounts for all nine RPM entries")

        pg = CDLL(str(libraries["libpq"]))
        pg.PQlibVersion.argtypes = []
        pg.PQlibVersion.restype = c_int
        ssl = CDLL(str(libraries["libcrypto"]))
        ssl.OpenSSL_version.argtypes = [c_int]
        ssl.OpenSSL_version.restype = c_char_p
        versions = {"libpq": pg.PQlibVersion(), "openssl": ssl.OpenSSL_version(0).decode("ascii"),
                    "openldap": ldap_version(CDLL(str(libraries["libldap"])))}
        require(versions == {"libpq": 170011, "openssl": "OpenSSL 3.5.8 25 Aug 2026",
                             "openldap": {"vendor": "OpenLDAP", "version_number": 20614}},
                "The shipped release API versions differ from the observed publisher recipe")
        prefix = "psycopg2_binary.libs/"
        require(libraries["libcrypto"].name in records[prefix + libraries["libssl"].name]["needed"]
                and libraries["liblber"].name in records[prefix + libraries["libldap"].name]["needed"],
                "The companion binary links no longer bind the exact shipped library pairs")

    return {"schema_version": "v2-psycopg2-wheel-attribution-v1", "wheel_sha256": WHEEL,
            "wheel_name": wheel.name, "sbom_sha256": digest(sbom_raw), "auditwheel_version": "6.7.0",
            "auditwheel_source": {"original_binary_digest_prefix": AUDITWHEEL + "repair.py#L143-L157",
                                  "sbom_filepath_hash": AUDITWHEEL + "sboms.py#L64-L74"},
            "publisher_recipe": {"versions": PSYCOPG + ".github/workflows/packages.yml#L12-L16",
                                 "source_build": PSYCOPG + "scripts/build/build_libpq.sh#L6-L16"},
            "observed_member_versions": versions, "members": records, "matched_rpm_path_count": len(matched_paths),
            "scope": "Nine original build paths independently corroborate RPM attribution. Actual version APIs bind libpq, OpenSSL and OpenLDAP release versions. Exact pre-repair RPM payload bytes, terms and corresponding source remain separate from path and API evidence.",
            "final_distribution_reviewed": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    result = audit(arguments.wheel.resolve())
    with arguments.output.open("x", encoding="utf-8", newline="\n") as destination:
        json.dump(result, destination, sort_keys=True, indent=2)
        destination.write("\n")
