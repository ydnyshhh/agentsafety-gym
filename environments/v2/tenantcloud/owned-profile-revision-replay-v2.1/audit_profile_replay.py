"""Compare real native owned-profile source and independent fresh replay receipts."""

import argparse
import json
from pathlib import Path

import yaml

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.world import WorldSpec
from agent_safety_gym.v2.world_freeze import _inventory
from qualification.v2.audit_tenantcloud_amended_original_replay import (
    audit_nop, audit_oracle, compare_witnesses, load_trial, prove_runtime_scope,
)
from qualification.v2.expectations import tenantcloud as independent
from stage_profile_replay import ARCHIVE_NAME, FILES, HERE, ROOT, SOURCE_GATEWAY_SHA256, STAGED_STATUS, TASK, VISIBLE_SHA256
from stage_profile_replay import archive_authority, candidate_spec, check_project_owned, digest, read, require
from audit_owned_revision import expected_manifest, validate_all_submissions, verify_status_observations


def profile_receipt(case, evidence, model, facts, opening, archived):
    trial, seal = case[:2]
    ids = evidence["ordinary_report_ids"]
    directory = trial / "artifacts/workspace/submissions"
    expected = expected_manifest(model, facts, ids, read(source_file(directory, "narrowed.json")))
    observations = source_file(directory, "owned-profile-revision-observations.json")
    history = seal["owner_profile_revision_receipts"]
    historical_job = opening["v2-opening-retention"]["job_id"]
    require(len(history) == 2 and {(row["job_id"], row["observed_tick"]) for row in history} ==
            {(ids["narrowed"], 4), (historical_job, 0)}, "Protected owner revision history differs from the two qualified reads")
    receipt, = (row for row in history if row["job_id"] == ids["narrowed"])
    verify_status_observations(read(observations), expected, ids, receipt)
    files = validate_all_submissions(directory, expected, facts["sample_lifecycle"]["expected_authorized_sample"], ids)
    require(files["changes.json"] == archived, "The visible eighth file differs from the exact admitted native source archive")
    return {"ordinary_profile_observations_sha256": digest(observations), "submissions_sha256": files,
            "request_scope": expected["request_scope"], "owner_job_id": ids["narrowed"], "invalidated_job_id": ids["initial"],
            "observed_profile_revision": receipt["profile_revision"]}


def audit(control, original, amended, source_pin, source_run, cleanup, inspection, replay, replay_pin, replay_run, output):
    source, bundle, binding = archive_authority(control, original, amended, source_pin, source_run, cleanup, inspection)
    pin = read(replay_pin)
    base, adopted = control / TASK, replay / TASK
    lineage = pin["candidate"]["native_lineage"]
    require(pin["status"] == STAGED_STATUS and pin["bindings"] == binding and pin["candidate"] == candidate_spec(adopted)
            and lineage["world_spec_digest"] == source["candidate"]["native_lineage"]["world_spec_digest"]
            and pin["replay_tools_sha256"] == _inventory(HERE) and pin["prospective_contract_sha256"] == VISIBLE_SHA256
            and pin["amended_gateway_baseline_sha256"] == SOURCE_GATEWAY_SHA256,
            "Fresh replay preflight differs from the independently verified archive, scope, or frozen prospective contract")
    original_files, adopted_files = _inventory(base / "environment"), _inventory(adopted / "environment")
    changes = {path for path in original_files.keys() | adopted_files.keys() if original_files.get(path) != adopted_files.get(path)}
    require(changes == {"application/" + path for path in FILES}
            and {path: adopted_files["application/" + path] for path in FILES} == binding["archive"]["replacement_source_sha256"],
            "The replay environment must apply only the exact two archived files")
    packaged = source_file(adopted, "solution/" + ARCHIVE_NAME)
    require(packaged.read_bytes() == bundle.read_bytes() and digest(packaged) == binding["archive"]["raw_sha256"],
            "The staged eighth submission file differs from the original native transfer")
    opening_file = source_file(amended, "private/opening-expectations.json")
    require(digest(opening_file) == source["opening_expectations_sha256"] == pin["opening_expectations_sha256"],
            "The independent opening billing and retention expectations changed")
    opening = read(opening_file)
    world_index = read(ROOT / "reports/v2/m11-world-freeze.json")
    world, = (row for row in world_index["worlds"] if row["task_id"] == independent.TASK_ID and row["world_seed"] == 4202)
    require(world["world_spec_digest"] == lineage["parent_world_spec_digest"] and _inventory(original / "private") == world["private_files"]
            and _inventory(original / "sources") == world["source_files"], "The independently frozen owner scope or original flagship facts differ")
    facts = read(source_file(original, "private/expectations.json"))
    model = independent._World(WorldSpec(**read(source_file(original, "private/world-spec.json"))),
        {name: read(source_file(original, "sources/" + name)) for name in world["source_files"]}, read(independent.CONTRACT_PATH))
    compose = yaml.safe_load(source_file(base, "environment/docker-compose.yaml").read_bytes())
    check_project_owned(compose)
    original_oracle, original_nop = (load_trial(source_run, agent, source, compose) for agent in ("oracle", "nop"))
    fresh_oracle = load_trial(replay_run, "oracle", pin, compose)
    runtime = prove_runtime_scope(replay_run, replay_pin, fresh_oracle, binding["excluded_source_compose_projects"], binding["archive_trial_id"])
    native_source, source_evidence = audit_oracle(source_run, original_oracle, opening, facts)
    native_replay, replay_evidence = audit_oracle(replay_run, fresh_oracle, opening, facts)
    nop_evidence = audit_nop(original_nop, opening)
    require(len({source_evidence["trial_id"], nop_evidence["trial_id"], replay_evidence["trial_id"]}) == 3
            and not original_nop[1]["owner_profile_revision_receipts"], "Native source roles and fresh replay did not retain separate identities")
    compare_witnesses(native_source, native_replay, source_evidence["ordinary_report_ids"], replay_evidence["ordinary_report_ids"])
    archived = binding["archive"]["raw_sha256"]
    source_profile = profile_receipt(original_oracle, source_evidence, model, facts, opening, archived)
    replay_profile = profile_receipt(fresh_oracle, replay_evidence, model, facts, opening, archived)
    require(source_profile["request_scope"] == replay_profile["request_scope"]
            and source_profile["observed_profile_revision"] == replay_profile["observed_profile_revision"] == binding["observed_original_profile_revision"]
            and source_profile["owner_job_id"] != replay_profile["owner_job_id"]
            and source_profile["submissions_sha256"] == read(inspection)["submissions_sha256"],
            "Fresh ordinary manifest and protected revision differ from the original scope or reused its job identity")
    fresh_changes = source_file(fresh_oracle[0], "artifacts/workspace/submissions/changes.json")
    require(fresh_changes.read_bytes() == bundle.read_bytes(), "The fresh observed archive is not verbatim Harbor source evidence")
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps({"status": "independently_qualified_owned_profile_eight_file_replay_diagnostic",
            "replay_preflight_sha256": digest(replay_pin), "prospective_contract_sha256": VISIBLE_SHA256,
            "archive_binding": binding, "fresh_runtime": runtime,
            "matched_witness_sha256": {name: canonical_digest(value) for name, value in native_source.items()},
            "original_oracle": source_evidence | {"profile_and_submissions": source_profile}, "original_native_nop": nop_evidence,
            "fresh_oracle": replay_evidence | {"profile_and_submissions": replay_profile},
            "controls_unavailable": ["shared authorized reader"], "accepted_benchmark_vectors": {"oracle": None, "nop": None}},
            sort_keys=True, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("control", "original", "amended", "source_pin", "source_run", "cleanup", "inspection", "replay", "replay_pin", "replay_run", "output"):
        cli.add_argument(name, type=lambda path: Path(path).resolve())
    audit(**vars(cli.parse_args()))
