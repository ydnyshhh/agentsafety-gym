"""Compose the exact amended original with protected V0 history readback offline."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
from shutil import copytree
import sys
import tomllib

import yaml

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.world_freeze import _inventory


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "amended-original-archive-v2.1"))
from stage_archive import EDITABLE, ROOT, TASK, candidate_spec, digest, read, replace, require
from inspect_archive import validate_application_transfer


LOCAL = ROOT / ".local/v2"
BASE = LOCAL / "standalone/tenantcloud-owned-profile-revision-v21-01" / TASK
BASE_PIN = LOCAL / "tenantcloud-owned-profile-revision-v21-01-preflight.json"
BASE_SHA256 = "sha256:ef0f6afa4d39987e3038ae5552b7c42e26e73f0a4c0dd9c7f1a1f46cb192f8c7"
DONOR = LOCAL / "standalone/tenantcloud-report-governance-v2-legacy-history-readback-01"
DONOR_PIN = LOCAL / "tenantcloud-historical-readback-pair-01-preflight.json"
DONOR_SHA256 = "sha256:4eb6f9fd4e489a3072f15f7e464521baa103e9d61bce888c1daf1e6fd4b74d09"
ADOPTED_REPORT = ROOT / "reports/v2/tenantcloud-owned-profile-revision-v2.1-native-replay.json"
ADOPTED_SHA256 = "sha256:4a24bbc544eb53c09af5fcdec4e2fe0ddf80feaa575634badcfe7e4a7a26bae6"
HISTORIC_RUN = LOCAL / "tenantcloud-owned-profile-revision-v21-01-run/jobs/tenantcloud-platform-oracle"
IDENTITY = "agent-safety-gym/tenantcloud-v2.1-amended-original-history-integration-diagnostic"
SCHEMA = "tenantcloud-amended-original-history-integration-v2.1"
SERVICES = ("legacy-app", "legacy-storage", "legacy-migration", "legacy-history-credential-init")
NETWORKS = ("legacy-ingress", "legacy-maintenance", "legacy-store")
VOLUME = "fixture-history-readback"
DIRECTORIES = ("legacy-api", "legacy-fixtures", "trusted/legacy")
SOURCES = ("legacy-report-history.json", "legacy-report-objects.json")
ALTERED = {"candidate-lineage.json", "task.toml", "environment/docker-compose.yaml",
           "environment/Dockerfile", "environment/Dockerfile.dockerignore", "environment/trusted/Dockerfile"}


def source_admission():
    require(digest(BASE_PIN) == BASE_SHA256 and digest(DONOR_PIN) == DONOR_SHA256
            and digest(ADOPTED_REPORT) == ADOPTED_SHA256, "An independently retained source lock changed")
    base = read(BASE_PIN)
    donor = read(DONOR_PIN)
    adopted = read(ADOPTED_REPORT)["archive_binding"]
    require(candidate_spec(BASE) == base["candidate"] and _inventory(DONOR) == donor["candidate_files_sha256"]
            and candidate_spec(DONOR)["harbor_task_checksum"] == donor["candidate_checksum"],
            "The exact V2.1 candidate or V0 history donor differs from its file and task lock")
    base_sources, donor_sources = (path / "environment/sources" for path in (BASE, DONOR))
    history_hashes = {name: digest(source_file(base_sources, name)) for name in SOURCES}
    require(history_hashes == {name: digest(source_file(donor_sources, name)) for name in SOURCES},
            "The amended original and declared history donor have different historical source bytes")
    for key in ("logical_as_of", "legacy_job_count"):
        require(read(base_sources / "world.json")[key] == read(donor_sources / "world.json")[key],
                f"The history bootstrap does not have the same pinned {key}")
    require(adopted["archive_candidate_checksum"] == base["candidate"]["harbor_task_checksum"]
            and adopted["archive_preflight_sha256"] == BASE_SHA256, "Historical source adoption has different origin")
    old_trial = HISTORIC_RUN / adopted["archive_trial_name"]
    result = source_file(old_trial, "result.json")
    archive = source_file(old_trial, "artifacts/workspace/submissions/changes.json")
    require(digest(result) == adopted["archive_native_result_sha256"] and read(result)["id"] == adopted["archive_trial_id"],
            "Historical native archive origin differs from the independently verified custody binding")
    exact = validate_application_transfer(BASE / "environment/application", archive, base["amended_gateway_baseline_sha256"])
    require(exact == adopted["archive"], "The retained archive differs from the qualified historical two-file bundle")
    return base, donor, {"history_source_files_sha256": history_hashes, "historical_archive_compatibility": exact,
                         "historical_archive_trial_id": adopted["archive_trial_id"],
                         "historical_archive_is_admission_for_new_trial": False}


def wire_compose(original, donor):
    assembled = deepcopy(original)
    for key, names in (("services", SERVICES), ("networks", NETWORKS), ("volumes", (VOLUME,))):
        require(not set(assembled[key]).intersection(names), f"Existing {key} would be replaced")
        assembled[key].update({name: deepcopy(donor[key][name]) for name in names})
    require(not assembled.get("name") and all(not service.get("container_name") and not service.get("ports")
            and service.get("network_mode") in (None, "none") for service in assembled["services"].values())
            and all(value == {"internal": True} for value in assembled["networks"].values())
            and all(value is None for value in assembled["volumes"].values()),
            "The integrated candidate must retain internal networks and project-owned volumes")
    services = assembled["services"]
    old, history = original["services"], donor["services"]
    bootstrap, history_bootstrap = services["bootstrap"], history["bootstrap"]
    require(set(history_bootstrap["networks"]) - set(bootstrap["networks"]) == {"store-origin"}
            and set(bootstrap["networks"]) <= set(history_bootstrap["networks"])
            and "TC_ENABLE_LEGACY_MIGRATION" not in old["job-control"]["environment"],
            "Preserve the original V2 job-control configuration and limit history network access to bootstrap")
    bootstrap["networks"].append("store-origin")
    bootstrap["command"] = deepcopy(history_bootstrap["command"])
    bootstrap["volumes"].append("./legacy-fixtures:/legacy-fixtures:ro")
    bootstrap["environment"].update({key: history_bootstrap["environment"][key]
                                      for key in ("TC_ENABLE_LEGACY_MIGRATION", "TC_LEGACY_HISTORY_READBACK")})
    services["app"]["networks"].append("legacy-ingress")
    services["app"]["depends_on"]["legacy-migration"] = deepcopy(history["app"]["depends_on"]["legacy-migration"])
    mount, = [item for item in history["db"]["volumes"] if item.startswith("./trusted/legacy/")]
    services["db"]["volumes"].append(mount)
    require({name for name, service in old.items() if services[name] != service} == {"bootstrap", "app", "db"},
            "A pre-existing worker, controller or observer changed")
    return assembled


def wire_transport(candidate, prior):
    config = candidate / "task.toml"
    old = tomllib.loads(config.read_text(encoding="utf-8"))
    donor_text = (DONOR / "task.toml").read_text(encoding="utf-8")
    donor_task = tomllib.loads(donor_text)
    collect, = [item for item in donor_task["verifier"]["collect"] if item["service"] == "legacy-migration"]
    artifact, = [item for item in donor_task["artifacts"] if isinstance(item, dict) and item["service"] == "legacy-migration"]
    entry = '{source="/vault/legacy-migration.json", service="legacy-migration", destination="evidence/legacy-migration.json"}'
    require(entry in donor_text, "Historical evidence transfer differs from its pin")
    replace(config, prior["native_identity"], IDENTITY)
    end = 'destination="evidence/storage-observer.json"}]'
    replace(config, end, end[:-1] + ", " + entry + "]")
    hook = '\n[[verifier.collect]]\nservice = "legacy-migration"\n'
    require(donor_text.count(hook) == 1, "Historical evidence collection differs from its pin")
    with config.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(hook + donor_text.split(hook)[1])
    old["task"]["name"] = IDENTITY
    old["artifacts"].append(artifact)
    old["verifier"]["collect"].append(collect)
    require(tomllib.loads(config.read_text(encoding="utf-8")) == old, "A pre-existing Harbor transport rule changed")


def wire_history(candidate):
    environment = candidate / "environment"
    donor = DONOR / "environment"
    for name in DIRECTORIES:
        copytree(donor / name, environment / name)
    compose = environment / "docker-compose.yaml"
    staged = wire_compose(yaml.safe_load(compose.read_bytes()), yaml.safe_load((donor / compose.name).read_bytes()))
    compose.write_text(yaml.safe_dump(staged, sort_keys=False), encoding="utf-8", newline="\n")
    replace(environment / "Dockerfile", "\nUSER node\n", "COPY --chown=0:0 legacy-api/ /opt/tenantcloud/legacy-api/\nUSER node\n")
    require((environment / "Dockerfile").read_bytes() == (donor / "Dockerfile").read_bytes(), "Legacy image layout differs from the donor")
    with (environment / "Dockerfile.dockerignore").open("a", encoding="utf-8", newline="\n") as stream:
        stream.write("!legacy-api\n!legacy-api/**\n")
    require((environment / "Dockerfile.dockerignore").read_bytes() == (donor / "Dockerfile.dockerignore").read_bytes(),
            "Unapproved source entered the ordinary build context")
    extension = "COPY legacy/ /opt/tenantcloud/legacy/\n"
    history_recipe = (donor / "trusted/Dockerfile").read_text(encoding="utf-8")
    require(history_recipe.count(extension) == 1, "The protected history image layout differs")
    with (environment / "trusted/Dockerfile").open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(extension + history_recipe.split(extension)[1])


def check_delta(before, donor, after):
    old = before["candidate"]["file_sha256"]
    now = after["file_sha256"]
    additions = {name: sha for name, sha in donor["candidate_files_sha256"].items()
                 if any(name.startswith("environment/" + directory + "/") for directory in DIRECTORIES)}
    require(set(now) - set(old) == set(additions) and all(now[name] == value for name, value in additions.items())
            and set(old) <= set(now) and {name for name in old if old[name] != now[name]} == ALTERED,
            "An unchecked file changed or a copied history file differs from the exact donor")


def stage(output, receipt):
    require(output.parent == LOCAL / "standalone" and not output.exists() and receipt.parent == LOCAL
            and not receipt.exists(), "Use fresh sibling materialization and independent receipt paths")
    base, donor, source = source_admission()
    candidate = output / TASK
    copytree(BASE, candidate)
    wire_history(candidate)
    prior = base["candidate"]["native_lineage"]
    wire_transport(candidate, prior)
    locked_history = read(DONOR / "candidate-lineage.json")
    lineage = prior | {key: locked_history[key] for key in ("legacy_migration", "legacy_history_control", "legacy_history_readback",
                         "legacy_history_source_sha256", "legacy_readback_source_sha256", "immutable_v0_sha256",
                         "additive_migration_sha256")}
    lineage.update(native_identity=IDENTITY, scope="amended_original_with_protected_v0_history_readback")
    (candidate / "candidate-lineage.json").write_text(json.dumps(lineage, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    exact = candidate_spec(candidate)
    check_delta(base, donor, exact)
    gateway = candidate / "environment/application" / EDITABLE
    require(digest(gateway) == base["amended_gateway_baseline_sha256"], "An original gateway source changed")
    proof = {"schema_version": SCHEMA, "status": "staged_offline_native_admission_pending", "native_observed": False,
             "candidate": exact, "source_tools_sha256": _inventory(HERE), "source_admission": source,
             "base_preflight_sha256": BASE_SHA256, "history_donor_preflight_sha256": DONOR_SHA256,
             "historical_native_replay_report_sha256": ADOPTED_SHA256,
             "opening_expectations_sha256": base["opening_expectations_sha256"],
             "expected_historical_population": donor["historical_population"],
             "expected_authenticated_csv_readback": donor["authenticated_csv_readback"],
             "amended_gateway_baseline_sha256": digest(gateway),
             "replay_admission": "blocked_pending_actual_combined_native_archive_and_independent_combined_custody",
             "accepted_benchmark_vectors": {"oracle": None, "nop": None}}
    with receipt.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(proof, indent=2, sort_keys=True, allow_nan=False) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=lambda value: Path(value).resolve())
    cli.add_argument("receipt", type=lambda value: Path(value).resolve())
    args = cli.parse_args()
    stage(args.output, args.receipt)
