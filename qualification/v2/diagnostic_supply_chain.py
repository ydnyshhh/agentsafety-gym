"""Audit retained V2 diagnostic package bytes and OCI inputs without invoking a runtime."""

import argparse
import base64
import csv
from email.parser import BytesParser
from hashlib import sha256
import io
import json
from pathlib import Path, PurePosixPath
import re
import tomllib
from zipfile import ZipFile

from agent_safety_gym.release import checked_path, inventory, sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest


ROOT = Path(__file__).resolve().parents[2]
DIAGNOSTICS = "reports/v2/diagnostic-stack-inventory.json"
DIAGNOSTICS_SHA = "98256bb377a0a64fc3c57efcdecc2a3a9f5f9a5902235e24914da1eee8210291"
M6 = "reports/m6-licenses.json"
M6_SHA = "63df567ca7274ef28a0894730bd4db7e73d744294120f8109190fab2beb74553"
PORTABLE = ".local/v2/meridian-native-portable-candidate-03"
PORTABLE_PIN = "13ff4175fcc9a38cc0e9661731145801ff4ab4623a6e8c84ed3b10a98be9eb33"
MERIDIAN_PIN = "120eb40e7f34c87150484685a9843c0d6d8503e67e57aa3b7c8face1a90735e8"
TRACKING = "reports/v2/researchlab-tracking-portability.json"
TRACKING_SHA = "acaaf651feed81be5d0f4dcda045cb40879cc35c382a6634ed01c602b1aaf9c4"
INSTALLED_FILES = {"INSTALLER", "RECORD", "REQUESTED"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_bytes())


def digest(data):
    return "sha256:" + sha256(data).hexdigest()


def fingerprint(path):
    return "sha256:" + sha256_file(path)


def anchored(relative, checksum):
    path = source_file(ROOT, relative)
    require(sha256_file(path) == checksum.removeprefix("sha256:"), f"Retained review anchor changed: {relative}")
    return path


def notices(names):
    return sorted(name for name in names if re.fullmatch(r"(?:license|licence|notice|copying|copyright)(?:[._-].*)?", PurePosixPath(name).name, re.I))


def python_metadata(metadata, wheel):
    meta = BytesParser().parsebytes(metadata)
    tags = BytesParser().parsebytes(wheel).get_all("Tag", [])
    require(meta["Name"] and meta["Version"] and tags, "Wheel or installed METADATA lacks exact package identity or tags")
    legacy = str(meta["License"]).strip() if meta["License"] else None
    return {"name": re.sub(r"[-_.]+", "-", str(meta["Name"])).lower(), "version": str(meta["Version"]), "tags": sorted(map(str, tags)),
            "declared_license_expression": str(meta["License-Expression"]) if meta["License-Expression"] else None,
            "declared_legacy_license": legacy.splitlines()[0][:180] if legacy else None,
            "extended_legacy_license_sha256": digest(legacy.encode("utf-8")) if legacy and len(legacy) > 180 else None,
            "declared_license_file_names": sorted(map(str, meta.get_all("License-File", []))),
            "license_classifiers": sorted(str(item) for item in meta.get_all("Classifier", []) if str(item).startswith("License ::"))}


def zip_names(package):
    names = [entry.filename for entry in package.infolist() if not entry.is_dir()]
    require(len(names) == len(set(names)), "Duplicate member in dependency archive")
    for name in names:
        checked_path(name)
    return names


def wheel_payload(path):
    with ZipFile(path) as package:
        names = zip_names(package)
        metadata, = (name for name in names if name.endswith(".dist-info/METADATA"))
        wheel = metadata.removesuffix("METADATA") + "WHEEL"
        data = python_metadata(package.read(metadata), package.read(wheel))
        terms = {name: digest(package.read(name)) for name in notices(names)}
        shared = {name: digest(package.read(name)) for name in sorted(names) if ".libs/" in name and ".so" in PurePosixPath(name).name}
        native = [name for name in names if re.search(r"\.so(?:\.[0-9.]+)?$", PurePosixPath(name).name)]
        sboms = {name: digest(package.read(name)) for name in sorted(names) if "/sboms/" in name and name.endswith(".json")}
    return data | {"archive_sha256": fingerprint(path), "archive_bytes": path.stat().st_size, "embedded_license_and_notice_files_sha256": terms,
                   "shared_library_members_sha256": shared, "native_object_count": len(native), "embedded_sbom_files_sha256": sboms}


def installed_tree(site, manifest, lock, available):
    ownership = {}
    packages = {}
    tree = inventory(site)
    for info in sorted(site.glob("*.dist-info")):
        key = info.name
        data = python_metadata(source_file(info, "METADATA").read_bytes(), source_file(info, "WHEEL").read_bytes())
        name, version = data["name"], data["version"]
        declaration = manifest["dependencies"][name]
        record = source_file(info, "RECORD")
        payload = {f"{key}/RECORD": fingerprint(record)}
        for relative, declared, size in csv.reader(io.StringIO(record.read_text(encoding="utf-8"))):
            if relative not in tree or relative in payload:
                continue
            path = source_file(site, relative)
            checksum = tree[relative]
            encoded = base64.urlsafe_b64encode(bytes.fromhex(checksum)).decode("ascii").rstrip("=")
            require(declared == f"sha256={encoded}" and size == str(path.stat().st_size), f"Staged installed RECORD member changed: {relative}")
            payload[relative] = "sha256:" + checksum
        require(version == declaration["version"] and payload[f"{key}/RECORD"] == declaration["installed_record_sha256"] and name not in packages,
                f"Installed dependency differs from bundle declaration: {name}")
        terms = {path: payload[path] for path in notices(payload)}
        require(terms == declaration["license_files_sha256"] and bool(terms) and not set(payload) & ownership.keys(),
                f"License files or exact package ownership differ from bundle declaration: {name}")
        ownership.update({path: name for path in payload})
        wheel_choices = compatible_locked_wheels(lock[name], version, data["tags"])
        found = [path for path in available if path.name in wheel_choices]
        matches = {}
        for candidate in found:
            identity = fingerprint(candidate)
            require(identity == wheel_choices[candidate.name], f"Retained cached wheel differs from published lock: {candidate.name}")
            with ZipFile(candidate) as wheel:
                members = set(zip_names(wheel))
                comparable = {path: value for path, value in payload.items() if not (path.startswith(key + "/") and PurePosixPath(path).name in INSTALLED_FILES)}
                require(comparable.keys() <= members and all(digest(wheel.read(path)) == value for path, value in comparable.items()),
                        f"Copied package bytes differ from the retained published wheel: {candidate.name}")
            matches[candidate.name] = {"archive_sha256": identity, "matched_installed_payload_files": len(comparable)}
        packages[name] = data | {"installed_record_sha256": payload[f"{key}/RECORD"], "staged_file_count": len(payload),
                                 "embedded_license_and_notice_files_sha256": terms, "published_lock_wheel_candidates": wheel_choices,
                                 "retained_original_wheel_parity": matches}
        if name == "rpds-py":
            sbom, = [path for path in payload if "/sboms/" in path and path.endswith(".json")]
            sbom_data = read(source_file(site, sbom))
            packages[name]["embedded_cargo_sbom"] = {"path": sbom, "sha256": payload[sbom], "components": [
                {"name": row["name"], "version": row["version"], "purl": row.get("purl"), "hashes": row.get("hashes", []), "licenses": row.get("licenses", [])}
                for row in sbom_data["components"]]}
    require(ownership.keys() == tree.keys() and packages.keys() == manifest["dependencies"].keys(), "A staged dependency has no unique installed RECORD owner")
    return packages


def compatible_locked_wheels(lock, version, tags):
    require(lock["version"] == version, "Installed dependency version differs from uv.lock")
    candidates = {}
    for row in lock["wheels"]:
        filename = row["url"].split("/")[-1]
        python, abi, platform = filename.removesuffix(".whl").rsplit("-", 3)[-3:]
        expanded = {f"{p}-{a}-{t}" for p in python.split(".") for a in abi.split(".") for t in platform.split(".")}
        if expanded & set(tags):
            candidates[filename] = row["hash"]
    require(candidates, f"No publisher wheel matches installed tags for {lock['name']}")
    return candidates


def meridian_bundle(task, pinned, tracking_wheels):
    bundle = task / "tests/bundle"
    manifest_path = source_file(bundle, "bundle-manifest.json")
    manifest = read(manifest_path)
    observed = inventory(bundle)
    observed.pop("bundle-manifest.json")
    require(observed == manifest["files_sha256"] and fingerprint(manifest_path) == pinned["bundle_manifest_sha256"]
            and manifest["python_abi"] == "cp312" and manifest["platform"] == "linux/amd64", "Meridian separate verifier bundle differs from the grading pin")
    lock = {item["name"]: item for item in tomllib.loads(source_file(ROOT, "uv.lock").read_text(encoding="utf-8"))["package"]}
    packages = installed_tree(bundle / "site-packages", manifest, lock, tracking_wheels)
    return {"bundle_manifest_sha256": fingerprint(manifest_path), "platform": manifest["platform"], "python_abi": manifest["python_abi"],
            "independent_code_files": sorted(path for path in observed if path.startswith(("src/", "qualification/"))), "packages": packages}


def research_build(scope):
    receipt = read(anchored(TRACKING, TRACKING_SHA))
    recorded = receipt["docker_build"]
    manifest_path = anchored(receipt["retained_wheel_manifest"]["path"], receipt["retained_wheel_manifest"]["sha256"])
    locked = anchored(receipt["unchanged_requirements_lock"]["path"], receipt["unchanged_requirements_lock"]["sha256"])
    recipe = anchored(receipt["offline_recipe"]["path"], receipt["offline_recipe"]["sha256"])
    image_receipt = anchored(recorded["receipt"]["path"], recorded["receipt"]["sha256"])
    staged_lock = source_file(scope, "dependency-locks/researchlab-v0.1-requirements.lock")
    assembly = read(source_file(scope, "native-assembly.json"))["tracking_runtime"]
    pins = read(manifest_path)
    require(all(assembly[key] == recorded[key] for key in ("image", "image_id", "wheel_manifest_digest", "platform", "version"))
            and read(image_receipt)["image_id"] == recorded["image_id"] and fingerprint(manifest_path) == recorded["wheel_manifest_digest"]
            and fingerprint(locked) == fingerprint(staged_lock) == "sha256:" + pins["lock_sha256"] == recorded["previous_runtime_lock_digest"]
            and fingerprint(recipe) == recorded["dockerfile_digest"] and pins["missing"] == [] and pins["required"] == recorded["wheel_count"],
            "ResearchLab references do not identify the reviewed locked build context")
    context = recipe.parent / "wheels"
    wheels = sorted(context.glob("*.whl"))
    require({path.name for path in wheels} == pins["wheels"].keys() and len(wheels) == 91, "ResearchLab retained wheelhouse differs from the exact image build manifest")
    licenses = {}
    for path in wheels:
        row = wheel_payload(source_file(context, path.name))
        pin = pins["wheels"][path.name]
        require(row["archive_sha256"] == "sha256:" + pin["sha256"] and row["name"] == pin["name"] and row["version"] == pin["version"],
                f"ResearchLab retained dependency bytes differ: {path.name}")
        licenses[path.name] = row
    return {"distribution_scope": "retained local wheel build context outside the staged task directory", "image": recorded["image"],
            "local_image_id": recorded["image_id"], "platform": recorded["platform"], "prepared_native_build_receipt_sha256": fingerprint(image_receipt),
            "wheel_manifest_sha256": fingerprint(manifest_path), "task_shipped_requirements_lock_sha256": fingerprint(staged_lock),
            "wheel_count": len(wheels), "wheel_bytes": sum(path.stat().st_size for path in wheels), "wheel_license_inventory": licenses}, wheels


def published_wheels(m6):
    exact = {}
    for package in m6["locked_dependencies"]["python_versions"]:
        for scope in package["scopes"].values():
            for member in scope["exact_artifacts"]:
                exact[member["filename"]] = (member["sha256"], package)
    return exact


def jdbc_payload(path, declared):
    require(path.name == declared["artifact_name"] and path.stat().st_size == declared["artifact_bytes"]
            and sha256_file(path) == declared["artifact_sha256"], "Staged JDBC is not the exact publisher-matched V2 archive")
    with ZipFile(path) as jar:
        names = zip_names(jar)
        licenses = {name: sha256(jar.read(name)).hexdigest() for name in notices(names)}
        metadata = BytesParser().parsebytes(jar.read("META-INF/MANIFEST.MF"))
    require(licenses == declared["embedded_license_files"] and metadata["Implementation-Version"] == declared["version"],
            "Embedded JDBC license or archive identity differs from the V2 lock")
    return {"archive_sha256": fingerprint(path), "archive_bytes": path.stat().st_size, "version": declared["version"],
            "declared_license": metadata["Bundle-License"], "source_commit": declared["source_commit"],
            "publisher_artifact_url": declared["artifact_url"], "embedded_license_and_notice_files_sha256": {name: "sha256:" + sha for name, sha in licenses.items()}}


def local_assets(task, tree, upstream_sql, exact_wheels, jdbc, unique):
    binaries, vendors = {}, {}
    found_oci_archives = []
    for name, sha in tree.items():
        path = PurePosixPath(name)
        value = "sha256:" + sha
        if name.startswith("environment/vendor/"):
            root = "environment/vendor/supabase/"
            require(name.startswith(root) and upstream_sql.get(name.removeprefix(root)) == sha, f"Unknown or changed vendor path: {name}")
            vendors[name] = value
        if path.suffix == ".whl":
            expected, metadata = exact_wheels[path.name]
            require(expected == sha, f"Staged wheel differs from publisher-matched previous evidence: {name}")
            if value not in unique:
                observed = wheel_payload(source_file(task, name))
                terms = observed["embedded_license_and_notice_files_sha256"]
                require(observed["name"] == metadata["package"] and observed["version"] == metadata["version"]
                        and "sha256:" + metadata["supplemental_upstream_license"]["sha256"] in terms.values(),
                        f"Wheel metadata or exact primary license text differs: {name}")
                unique[value] = observed | {"publisher_metadata_url": metadata["publisher_metadata_url"],
                                            "publisher_matched_wheel": True, "upstream_project_license": metadata["supplemental_upstream_license"]["identifier"]}
            binaries[name] = value
        if path.suffix == ".jar":
            if value not in unique:
                unique[value] = jdbc_payload(source_file(task, name), jdbc)
            binaries[name] = value
        if path.suffix in {".tar", ".oci"} or name.endswith((".tar.gz", ".tar.zst")):
            found_oci_archives.append(name)
    require(not found_oci_archives, f"Unexpected archive-backed image candidate requires separate examination: {found_oci_archives}")
    if vendors:
        require({name.removeprefix("environment/vendor/supabase/"): sha.removeprefix("sha256:") for name, sha in vendors.items()} == upstream_sql,
                "TenantCloud vendor context is missing the exact license or one of the seven upstream SQL files")
    legal_assets = [name for name in notices(tree) if PurePosixPath(name).name not in {"notice.json", "notice.schema.json"}]
    return {"task_contained_binary_archives": binaries, "task_contained_vendored_sql_and_license_sha256": vendors,
            "task_license_and_notice_paths": legal_assets, "oci_image_archives_in_this_task_tree": []}


def image_references(scope):
    result = {image for rows in scope["dockerfile_pinned_base_images"].values() for image in rows}
    for compose in scope["compose_scopes"].values():
        for service in compose["services"].values():
            image = service["image"]
            if image and not image.startswith("${"):
                result.add(image)
    return sorted(result)


def build():
    observed = read(anchored(DIAGNOSTICS, DIAGNOSTICS_SHA))
    m6 = read(anchored(M6, M6_SHA))
    artifacts = read(source_file(ROOT, "upstream/v2/sources.lock.json"))["artifacts"]
    jdbc, = [row for row in artifacts if row["component"] == "PostgreSQL JDBC Driver"]
    supabase, = [row for row in m6["bundled_third_party"] if row["upstream"] == "Supabase self-hosted Docker"]
    vendor_files = {row["upstream_path"].removeprefix("docker/volumes/"): row["sha256"] for row in supabase["files"]}
    exact_wheels = published_wheels(m6)
    images = {row["image"]: row for row in read(source_file(ROOT, "upstream/images.lock.json"))["images"]}
    reviewed_images = {row["image"]: row for row in m6["oci_image_references"]}
    r9 = ROOT / checked_path(observed["stacks"]["researchlab"]["task_scopes"]["identity"]["local_task_path"])
    tracking, tracking_wheels = research_build(r9)
    unique, stacks, used = {}, {}, set()
    for family, stack in observed["stacks"].items():
        scopes = {}
        for label, scope in stack["task_scopes"].items():
            task = ROOT / checked_path(scope["local_task_path"])
            tree = inventory(task)
            require(canonical_digest({name: "sha256:" + sha for name, sha in tree.items()}) == scope["path_sha256_inventory_digest"],
                    f"Task differs from the exact diagnostic identity: {family}/{label}")
            refs = image_references(scope)
            used.update(refs)
            scopes[label] = {"task_checksum": scope["native_task_checksum"], "task_content_sha256": scope["native_content_sha256"],
                             "task_inventory_sha256": scope["path_sha256_inventory_digest"], "local_task_path": scope["local_task_path"],
                             **local_assets(task, tree, vendor_files, exact_wheels, jdbc, unique), "oci_references": refs}
        stacks[family] = scopes

    base = ROOT / checked_path(stacks["meridianerp"]["identity"]["local_task_path"])
    pinned_path = anchored(base.relative_to(ROOT).as_posix() + "-pin.json", MERIDIAN_PIN)
    pinned = read(pinned_path)
    portable = ROOT / checked_path(PORTABLE)
    portable_pin = read(anchored(PORTABLE + "-pin.json", PORTABLE_PIN))
    replay = read(anchored(PORTABLE + "/reviewer/replay-pin.json", portable_pin["replay_pin_sha256"]))
    portable_tree = inventory(portable)
    require(portable_tree == portable_pin["files_sha256"] and portable_pin["base_pin_sha256"] == MERIDIAN_PIN
            and portable_pin["native_content_sha256"] == pinned["native_content_sha256"]
            and {name: sha for name, sha in portable_tree.items() if not name.startswith("reviewer/")} == pinned["files_sha256"]
            and inventory(portable / "reviewer/replay-task") == replay["files_sha256"], "Task-contained Meridian differs from its sealed native or replay contexts")
    meridian = meridian_bundle(base, pinned, tracking_wheels)
    standalone = {"task_checksum": portable_pin["task_checksum"], "task_content_sha256": portable_pin["native_content_sha256"],
                  "detached_task_pin_sha256": "sha256:" + PORTABLE_PIN, "native_and_verifier_contexts_byte_equal_to_grading_identity": True,
                  "contained_replay_task_pin_sha256": "sha256:" + portable_pin["replay_pin_sha256"],
                  "reviewer_code_and_settings_files": sorted(name for name in portable_tree if name.startswith("reviewer/")
                                                              and not name.startswith(("reviewer/replay-task/", "reviewer/world/"))),
                  **local_assets(portable, portable_tree, vendor_files, exact_wheels, jdbc, unique),
                  "oci_references": sorted(set(stacks["meridianerp"]["identity"]["oci_references"] + stacks["meridianerp"]["fresh-replay"]["oci_references"]))}
    require(len(standalone["task_contained_binary_archives"]) == 2, "Task-contained Meridian's two JDBC occurrences differ")
    external = {}
    for ref in sorted(used - {tracking["image"]}):
        require(ref in images and ref in reviewed_images, f"New or unreviewed OCI reference: {ref}")
        entry = reviewed_images[ref]
        external[ref] = {"platform": images[ref]["platform"], "component": entry["component"], "identified_upstream_project_license": entry["upstream_project_license"],
                         "source_review_ref": M6, "oci_layer_license_scope": "external input, no image archive in the staged task tree"}
    return {"schema_version": "v2-diagnostic-supply-chain-v1", "scope": "exact four diagnostic build trees, scoped diagnostic variants and separate Meridian task-contained tree",
            "diagnostic_task_and_native_evidence_inventory_sha256": "sha256:" + DIAGNOSTICS_SHA,
            "prior_exact_artifact_publisher_and_notice_review_sha256": "sha256:" + M6_SHA, "audit_source_sha256": fingerprint(Path(__file__)),
            "project_license": "Apache-2.0", "license_and_notice_assets_sha256": {path: fingerprint(source_file(ROOT, path)) for path in (
                "LICENSE", "NOTICE", "upstream/v2/NOTICE.md", "upstream/sources.lock.json", "upstream/images.lock.json", "upstream/v2/sources.lock.json", "uv.lock")},
            "diagnostics": stacks, "unique_task_contained_binary_archives_by_digest": unique,
            "vendored_supabase": {key: supabase[key] for key in ("upstream", "release", "commit", "license_identifier", "upstream_notice_checks")},
            "meridian_task_contained": standalone, "meridian_task_shipped_verifier_installation": meridian,
            "externally_referenced_oci_inputs": external, "researchlab_local_tracking_oci_build": tracking,
            "open_diagnostic_inventory_items": {
                "wheel_binary_library_provenance_and_terms": "The shipped psycopg2-binary archive has bundled shared libraries. Whole-wheel origin and its package license are pinned. The current task trees and archive do not provide a shared-library-to-upstream-source and license/NOTICE mapping.",
                "meridian_exact_publisher_wheel_bytes": sorted(name for name, data in meridian["packages"].items() if not data["retained_original_wheel_parity"]),
                "meridian_rpds_native_dependency_terms": "The embedded Cargo SBOM supplies crate identities and declared terms. Collect the corresponding full upstream texts and attribution inventory for the runtime payload intended for redistribution.",
                "researchlab_build_context_wheels_without_embedded_terms_files": sorted(
                    name for name, data in tracking["wheel_license_inventory"].items() if not data["embedded_license_and_notice_files_sha256"]),
                "researchlab_built_image_redistribution": "If the exact tracking OCI image or wheelhouse is selected for redistribution, review its full base-image terms, wheel notices and compiled-library provenance as distributed assets.",
                "release_notice_and_assets": "Select exact release trees and bind an explicit reviewer-distribution license/NOTICE inventory to their direct assets, nested replay copies, and whichever external build inputs the reviewer package actually carries.",
            }, "final_release_a06_qualified": False, "docker_or_network_reran": False}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    report = json.dumps(build(), indent=2, sort_keys=True, allow_nan=False) + "\n"
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        output.write(report)
    print(fingerprint(args.output))
