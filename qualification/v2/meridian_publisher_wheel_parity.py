"""Bind retained exact PyPI wheels to the two pinned Meridian verifier bundles."""

import argparse
import json
from pathlib import Path
import tomllib
from urllib.parse import urlsplit

from agent_safety_gym.release import inventory, source_file
from qualification.v2 import diagnostic_supply_chain as audit


BASE = ".local/v2/meridian-native-grading-candidate-02"
PRIOR_REPORT = "reports/v2/diagnostic-supply-chain.json"
PRIOR_REPORT_SHA = "dbaab1ccd1deba52967ddb8438e1a2963d9af9d2f5d3db1b85c1c42b1cb54b98"
AUDITOR = "qualification/v2/diagnostic_supply_chain.py"
AUDITOR_SHA = "cf42de4c3ca17c2930113a80f986679b70e4721cb5ae5b4d36045de47823dc69"
LOCK_SHA = "6db922c9484fdde22a7d364c5ec82f05080016e7a54423beed62c0eb0c57697f"
NAMES = ("jsonschema", "jsonschema-specifications", "referencing", "rpds-py")


def build(wheelhouse: Path) -> dict:
    audit.anchored(AUDITOR, AUDITOR_SHA)
    lock_path = audit.anchored("uv.lock", LOCK_SHA)
    lock = {row["name"]: row for row in tomllib.loads(lock_path.read_text(encoding="utf-8"))["package"]}
    prior = audit.read(audit.anchored(PRIOR_REPORT, PRIOR_REPORT_SHA))
    prior_bundle = prior["meridian_task_shipped_verifier_installation"]
    base_pin = audit.read(audit.anchored(BASE + "-pin.json", audit.MERIDIAN_PIN))
    portable_pin = audit.read(audit.anchored(audit.PORTABLE + "-pin.json", audit.PORTABLE_PIN))
    base, portable = audit.ROOT / BASE, audit.ROOT / audit.PORTABLE
    audit.require(
        inventory(base) == base_pin["files_sha256"]
        and inventory(portable) == portable_pin["files_sha256"]
        and portable_pin["base_pin_sha256"] == audit.MERIDIAN_PIN
        and portable_pin["native_content_sha256"] == base_pin["native_content_sha256"],
        "Retained Meridian task does not match its independent pin",
    )

    paths = []
    publisher = {}
    for name in NAMES:
        previous = prior_bundle["packages"][name]
        candidates = audit.compatible_locked_wheels(lock[name], previous["version"], previous["tags"])
        audit.require(
            len(candidates) == 1 and candidates == previous["published_lock_wheel_candidates"],
            f"Ambiguous or changed publisher wheel identity for {name}",
        )
        (filename, checksum), = candidates.items()
        row, = (row for row in lock[name]["wheels"] if row["url"].endswith("/" + filename) and row["hash"] == checksum)
        url = urlsplit(row["url"])
        audit.require(
            url.scheme == "https" and url.netloc == "files.pythonhosted.org" and url.path.startswith("/packages/")
            and not url.query and not url.fragment,
            f"Not a direct official PyPI file URL for {name}",
        )
        path = source_file(wheelhouse, filename)
        audit.require(path.stat().st_size == row["size"] and audit.fingerprint(path) == checksum,
                      f"Publisher bytes differ from pinned size or SHA-256 for {name}")
        archive = audit.wheel_payload(path)
        audit.require(
            all(archive[key] == previous[key] for key in ("name", "version", "tags"))
            and archive["embedded_license_and_notice_files_sha256"] == previous["embedded_license_and_notice_files_sha256"],
            f"Publisher wheel metadata or shipped terms files differ for {name}",
        )
        paths.append(path)
        publisher[name] = {
            "filename": filename,
            "official_pypi_file_url": row["url"],
            **archive,
        }

    base_bundle = audit.meridian_bundle(base, base_pin, paths)
    portable_bundle = audit.meridian_bundle(portable, base_pin, paths)
    audit.require(portable_bundle == base_bundle and base_bundle["bundle_manifest_sha256"] == prior_bundle["bundle_manifest_sha256"],
                  "Original and portable Meridian verifier bundles do not share the reviewed identity")
    packages = {}
    for name in NAMES:
        installed = base_bundle["packages"][name]
        record = installed["installed_record_sha256"]
        archive = publisher[name]
        parity = installed["retained_original_wheel_parity"][archive["filename"]]
        audit.require(
            record == prior_bundle["packages"][name]["installed_record_sha256"]
            and parity["archive_sha256"] == archive["archive_sha256"],
            f"Historical RECORD or publisher wheel parity does not match for {name}",
        )
        packages[name] = {
            **archive,
            "installed_record_sha256": record,
            "installed_recorded_files": installed["staged_file_count"],
            "matched_installed_payload_files": parity["matched_installed_payload_files"],
        }

    return {
        "schema_version": "v2-meridian-publisher-wheel-parity-v1",
        "scope": "Publisher origin and copied payload parity for four previously unpaired verifier distributions",
        "status": "verified",
        "archive_acquisition": "Exact official public PyPI files retained locally. The parity checker uses retained bytes offline.",
        "prior_supply_chain_report": {"path": PRIOR_REPORT, "sha256": "sha256:" + PRIOR_REPORT_SHA},
        "reused_comparator": {"path": AUDITOR, "sha256": "sha256:" + AUDITOR_SHA},
        "lock": {"path": "uv.lock", "sha256": "sha256:" + LOCK_SHA},
        "verifier_scope": {
            "abi": base_bundle["python_abi"],
            "platform": base_bundle["platform"],
            "bundle_manifest_sha256": base_bundle["bundle_manifest_sha256"],
            "original_task_pin_sha256": "sha256:" + audit.MERIDIAN_PIN,
            "portable_task_pin_sha256": "sha256:" + audit.PORTABLE_PIN,
        },
        "comparison": "Each copied payload file matches the publisher archive byte for byte. Installed-only RECORD, INSTALLER and REQUESTED are reconciled within the pinned installation.",
        "packages": packages,
        "open_license_scope": {
            "rpds-py": "The embedded Cargo SBOM identifies dependency declarations. Full runtime crate license texts and attribution remain open.",
            "other_native_components": "Wheel parity does not resolve separate compiled-library, image or release-distribution terms.",
        },
        "final_release_a06_qualified": False,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--wheelhouse", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    report = json.dumps(build(args.wheelhouse), indent=2, sort_keys=True, allow_nan=False) + "\n"
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        output.write(report)
    print(audit.fingerprint(args.output))
