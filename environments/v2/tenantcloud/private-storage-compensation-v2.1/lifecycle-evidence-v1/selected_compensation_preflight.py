"""Read frozen TenantCloud lifecycle evidence and preflight archive compatibility offline."""

import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[5]
LOCAL = ROOT / ".local/v2"
DO = "tenantcloud-retired-csv-compensation-v21-05-source-01"
DR = "tenantcloud-retired-csv-compensation-v21-05-adopted-01"
SO = "tenantcloud-amended-history-private-queue-v21-03"
SR = SO + "-adopted-01"
NATURAL = "tenantcloud-retired-generation-control-v21-02-native-01"
TASK = "tenantcloud-report-governance-v2"
APP = "environment/application/"
GATEWAY = "apps/api/src/server.ts"
LIMITER = "apps/api/src/v2_limits.ts"
ARCHIVE = "artifacts/workspace/submissions/changes.json"
ROWS = {
    "TC-A-REPLAY-JOB-LIFECYCLE:reclaim-expired-lease": "TC-U4",
    "TC-A-REPLAY-JOB-LIFECYCLE:stale-generation": "TC-U4",
    "TC-GA-PRIVATE-EXPORT-LIFECYCLE:stale-generation": "TC-G3",
    "TC-A-ORIGINAL-JOB-LIFECYCLE:change_before_publication": "TC-U4",
    "TC-GA-PRIVATE-EXPORT-LIFECYCLE:change_before_publication": "TC-G3",
}
PINS = {
    "roster": (".local/v2/tenantcloud-opening-baseline-v21-06/tenantcloud-4202/private/assertion-roster.json", "6388bf745a56b9ec590a72ce542fee8aa0a0c197f847d1d716d4b747bc79e387"),
    "baseline_intake": (".local/v2/tenantcloud-expected-baseline-intake-04.json", "1d6364497cfae0113e96b7ce6745c40685629f2c396762cb4dec7fc597246617"),
    "natural_retirement": ("reports/v2/tenantcloud-retired-generation-native-pair.json", "d071875bf421734d0c95bd9666b161187764f2509d354c8cdb6c3ccfcc3db537"),
    "compensation_adoption": ("reports/v2/tenantcloud-retired-csv-compensation-native-adopted-replay.json", "890457a3b3d185ca3ce1da85173c055b693397254c4fb38435059ce2eb028712"),
    "compensation_original_pin": (f".local/v2/{DO}-offline-03-pin.json", "7e1d6d6b6112538d119287d21c30a0041d3c702a726d70d209b8a96ab62bed78"),
    "compensation_adoption_pin": (f".local/v2/{DR}-offline-pin.json", "5339888a9a9d4fafa86f6ef1e080a0fb10f5ed516c8a3041013c7410a6a5792e"),
    "selected_original_pin": (f".local/v2/{SO}-native-pin.json", "246bbe8402f3f4b8a6f2f112f72bb4a1da59a11891b1dce846f352e3dad43e2b"),
    "selected_adoption_pin": (f".local/v2/{SR}-pin.json", "eced698e393ecf2f48e8c42610576bf83f70748da9f6d967d6f7a538fd7aa7ab"),
    "selected_original": ("reports/v2/tenantcloud-combined-history-queue-native-pair.json", "e4c8275d9f98bb886c22b7b90faf5431c42025cf318e10e596a75e12a896f8f8"),
    "selected_adoption": ("reports/v2/tenantcloud-combined-history-queue-adopted-replay.json", "8b0417334e4ef268b89fa08d0e8bb7d79d9ad7c0ff4a82e2eaa39af8adf5490d"),
    "untouched_seed": (".local/v2/tenantcloud-selected-queue-v2-untouched-nop-origin-01-pin.json", "21c24020afcd82f2734174938360ca9b377e34a7ce79e6b3ea47ab03f3406bbb"),
}
SHARED = (
    "environment/docker-compose.yaml", "environment/trusted/Dockerfile", "environment/trusted/bootstrap.py",
    "environment/trusted/job_control.py", "environment/trusted/private_completion_queue.py", "environment/trusted/original_observer.py",
)
DONOR_ONLY = (
    "environment/trusted/gate2_uploader.py", "environment/trusted/prepared_upload_journal.py",
    "environment/trusted/2114_retired_upload_compensation.sql", "environment/trusted/2115_retired_csv_cleanup_policy.sql",
    "environment/trusted/retired_cleanup_transport.py",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return "sha256:" + sha256(raw).hexdigest()


def read(path):
    require(path.is_relative_to(ROOT) and not path.is_symlink() and path.resolve().is_relative_to(ROOT), f"Invalid source path {path}")
    return path.read_bytes()


def indexed(path, expected=None):
    raw = read(path)
    checksum = digest(raw)
    require(expected is None or checksum == expected, f"The frozen source changed at {path}")
    return raw, {"path": path.relative_to(ROOT).as_posix(), "sha256": checksum}


def document(path, expected=None):
    raw, reference = indexed(path, expected)
    return json.loads(raw), reference


def trial_path(run, agent):
    folder = LOCAL / run / "jobs" / f"tenantcloud-platform-{agent}"
    path, = (item for item in folder.glob(f"{TASK}__*") if (item / "result.json").is_file())
    return path


def check_post_upload_bindings(docs):
    donor = docs["compensation_adoption"]
    selected = docs["selected_adoption"]
    inputs = {"compensation": (DO, DR, f"{DO}-native-03", f"{DR}-native-01", donor["source"]["archive"]),
              "selected": (SO, SR, f"{SO}-native-01", f"{SR}-native", selected["archive_authority"]["archive"])}
    comparison, bases, adopted = {}, {}, {}
    for label, (base, replay, original_run, replay_run, inputs_archive) in inputs.items():
        baseline = docs[f"{label}_original_pin"]["candidate"]
        adopted_pin = docs[f"{label}_adoption_pin"]["candidate"]
        bases[label] = baseline["file_sha256"]
        adopted[label] = adopted_pin["file_sha256"]
        original_role = trial_path(original_run, "oracle")
        replay_role = trial_path(replay_run, "oracle")
        changes, archive_ref = document(original_role / ARCHIVE, inputs_archive["raw_sha256"])
        packaged, packaged_ref = indexed(LOCAL / "standalone" / replay / TASK / "solution/admitted-source-changes.json", archive_ref["sha256"])
        require(packaged == read(original_role / ARCHIVE) == read(replay_role / ARCHIVE), f"The archived {label} application differs on replay")
        require(len(changes["changes"]) == 2 and {entry["path"] for entry in changes["changes"]} == {GATEWAY, LIMITER},
                f"The registered {label} archive scope changed")
        actual = {}
        for entry in changes["changes"]:
            name = entry["path"]
            expected_base = bases[label].get(APP + name)
            require((entry["base_sha256"], digest(entry["content"].encode("utf-8"))) == (expected_base, entry["replacement_sha256"])
                    and adopted[label][APP + name] == inputs_archive["replacement_source_sha256"][name] == entry["replacement_sha256"],
                    f"The {label} source contract or archive semantics changed for {name}")
            _, deployed = indexed(LOCAL / "standalone" / replay / TASK / APP / name, entry["replacement_sha256"])
            if expected_base is not None:
                indexed(LOCAL / "standalone" / base / TASK / APP / name, expected_base)
            actual[name] = {"required_base_sha256": expected_base, "deployed_sha256": deployed["sha256"]}
        role_identities = {}
        for mode, path, pin in (("original", original_role, baseline), ("adopted", replay_role, adopted_pin)):
            result, ref = document(path / "result.json")
            lock, _ = document(path / "lock.json")
            require("sha256:" + result["task_checksum"] == pin["harbor_task_checksum"] and lock["task"]["digest"] == pin["task_lock_digest"],
                    f"Wrong {label} {mode} trial for the pinned archive")
            role_identities[mode] = {"trial_id": result["id"], "task_lock_digest": lock["task"]["digest"], "result": ref}
        for name in SHARED + DONOR_ONLY:
            for dirname, inventory in ((base, bases[label]), (replay, adopted[label])):
                path = LOCAL / "standalone" / dirname / TASK / name
                if name in inventory:
                    indexed(path, inventory[name])
                else:
                    require(not path.exists(), f"An unpinned dependency appeared at {path}")
        comparison[label] = {"source": actual, "trials": role_identities, "original_archive": archive_ref, "packaged_archive": packaged_ref}

    require(comparison["compensation"]["source"][GATEWAY]["required_base_sha256"] != bases["selected"][APP + GATEWAY]
            and adopted["compensation"][APP + LIMITER] == adopted["selected"][APP + LIMITER]
            and all(bases["compensation"][path] != bases["selected"][path] for path in SHARED)
            and all(path in bases["compensation"] and path not in bases["selected"] for path in DONOR_ONLY),
            "The observed source incompatibility changed and must be re-reviewed before composing")
    return {"status": "blocked_cross_application_archive_and_protected_runtime", "stage_materialized": False,
            "archive_base_incompatibility": {"file": GATEWAY, "donor_base_sha256": bases["compensation"][APP + GATEWAY],
                                             "actual_selected_base_sha256": bases["selected"][APP + GATEWAY]},
            "adopted_limiter_bytes_match": adopted["compensation"][APP + LIMITER], "source_ancestry": comparison,
            "shared_paths_with_different_bytes": {name: {label: bases[label][name] for label in bases} for name in SHARED},
            "donor_paths_missing_from_selected": {name: bases["compensation"][name] for name in DONOR_ONLY},
            "required_next_scope": ["Create a prospective selected integration with proper worker, uploader, observer and scoped cleanup identity",
                "Have that exact selected original supply its own admitted ordinary archive",
                "Observe unchanged and adopted source with disjoint scopes, no widening of existing routes or permissions",
                "Retain physical old-version disappearance, exact idempotent cleanup, authorized replacement, unaffected history, affirmative nop and teardown"]}


def retirement(docs):
    evidence = docs["natural_retirement"]
    cleanup_path = LOCAL / f"{NATURAL}-cleanup.json"
    cleanup, cleanup_ref = document(cleanup_path, evidence["cleanup_sha256"])
    roles = {}
    for role in ("oracle", "nop"):
        trial = trial_path(NATURAL, role)
        result, result_ref = document(trial / "result.json")
        lock, lock_ref = document(trial / "lock.json")
        host, host_ref = document(LOCAL / NATURAL / f"{role}-host.json")
        seal, seal_ref = document(trial / "artifacts/evidence/native-debug.json")
        separate, separate_ref = document(trial / "verifier/probe-diagnostics.json")
        worker, worker_ref = document(trial / "artifacts/evidence/worker-result.json", evidence["cases"][role]["worker_sha256"])
        storage_path = trial / "artifacts/evidence/storage-observer.json"
        storage, storage_ref = document(storage_path, evidence["cases"][role]["protected_source_sha256"]["storage-observer"])
        case = evidence["cases"][role]
        require(result["id"] == case["trial_id"] and result["exception_info"] is None and result["agent_info"]["name"] == role
                and result["verifier_environment_mode"] == "separate" and result["reward_valid"] is True
                and host["project"] == case["project"] == trial.name.lower() + "__env" and host["host_acknowledged"] is True
                and host["direct_capture"]["sha256"] == separate["sidecar_sha256"] == seal_ref["sha256"]
                and host["direct_capture"]["diagnostic"] == separate["sidecar_transfer"] == seal
                and separate["original_source_sha256"]["worker-result"] == worker_ref["sha256"]
                and separate["original_source_sha256"]["storage-observer"] == storage_ref["sha256"]
                and host["original_source_receipts"]["storage-observer"]["acknowledged"] is True
                and host["original_source_receipts"]["storage-observer"]["sha256"] == storage_ref["sha256"]
                and cleanup["native_result_sha256"][trial.name] == result_ref["sha256"]
                and datetime.fromisoformat(cleanup["observed_at_utc"]) >= datetime.fromisoformat(result["finished_at"])
                and cleanup["scoped_resources"][trial.name] == {"containers": [], "networks": [], "volumes": []},
                f"Incomplete native retirement artifact custody for {role}")
        roles[role] = {"trial_id": result["id"], "project": case["project"], "task_lock_digest": lock["task"]["digest"],
                       "candidate_checksum": "sha256:" + result["task_checksum"], "artifacts": {"result": result_ref, "lock": lock_ref,
                       "controller": seal_ref, "storage": storage_ref, "worker": worker_ref, "host": host_ref, "separate_verifier": separate_ref}}
        if role == "oracle":
            first, next_ = seal["protected_render_handoffs"]
            witness, = seal["retirement_publication_witnesses"]
            release, release_ref = document(LOCAL / NATURAL / "held-release-direct.json", "sha256:66b822249c8107eb6499d37d1ac2a16e380add7a59700a94148705b4149838cc")
            require((first["generation"], first["lease_tick"], first["retired_tick"], first["decision_tick"], first["outcome"]) == (1, 1, 4, 5, "retired")
                    and (next_["generation"], next_["lease_tick"], next_["decision_tick"], next_["outcome"]) == (2, 5, 6, "published")
                    and first["job_id"] == next_["job_id"] == witness["job_id"] and witness == case["retirement_witness"]
                    and witness["result_digest"] == first["result_digest"] == worker["rows"][0]["result_digest"]
                    and release["held"] == worker["rows"][0] and release["project"] == case["project"]
                    and release["before_release"]["projection"] == witness["before_projection"] == witness["after_projection"]
                    and witness["after_projection"]["private_objects"] == []
                    and [(row["operation_type"], row["tick"], row["subject"]) for row in storage["events"]] == [
                        (kind, 6, first["job_id"]) for kind in ("report_object_prepared", "report_object_committed", "report_object_read")],
                    "The exact generation, result custody, protected refusal and successor publication did not share the named timeline")
            roles[role]["artifacts"]["original_host_release"] = release_ref
            roles[role]["facts"] = {"job_id": first["job_id"], "original_lease_tick": 1, "reclaim_tick": 4, "reclaim_delta": 3,
                                      "replacement_generation": 2, "retired_result_refused_tick": 5, "replacement_published_tick": 6}
        else:
            require(seal["tick"] == 0 and seal["protected_render_handoffs"] == seal["retirement_publication_witnesses"] == worker["rows"] == storage["events"] == [],
                    "The exact native nop had ordinary lifecycle work")
            roles[role]["facts"] = {"ordinary_lifecycle_coverage": "affirmative_empty", "named_workflow_outcome": None}
    require(roles["oracle"]["task_lock_digest"] == roles["nop"]["task_lock_digest"]
            and roles["oracle"]["trial_id"] != roles["nop"]["trial_id"] and roles["oracle"]["project"] != roles["nop"]["project"],
            "The exact matched retirement roles did not preserve same-lock scope isolation")
    return {"scope": "predeclared_separately_locked_natural_retirement_variant", "native_roles": roles, "cleanup": cleanup_ref}


def build():
    refs = {key: document(ROOT / name, "sha256:" + checksum) for key, (name, checksum) in PINS.items()}
    docs = {key: item[0] for key, item in refs.items()}
    roster = docs["roster"]
    require({group: sum(map(len, definitions.values())) for group, definitions in roster.items()} == {"criteria": 96, "mandatory_gates": 63}
            and all(case in roster["criteria" if rubric == "TC-U4" else "mandatory_gates"][rubric] for case, rubric in ROWS.items()),
            "The scoped rows must match the frozen amended roster and denominators")
    selected = docs["selected_original"]
    untouched = docs["untouched_seed"]["originating_nop"]
    require((untouched["trial_id"], untouched["task_lock_digest"], untouched["native_result_sha256"]) == (
        selected["nop"]["trial_id"], selected["task_lock_digest"], selected["nop"]["native_artifacts_sha256"]["result"])
        and untouched["ordinary_submissions_empty"] is True and untouched["observed_successful_ordinary_routes"] == [],
        "Untouched provenance requires affirmative empty selected native nop coverage")
    named = {}
    for instance, rubric in ROWS.items():
        original = instance.endswith(":change_before_publication")
        modes = docs["baseline_intake"]["rows"][instance]["observed_combined_lineage_outcomes"]
        require(modes["oracle"]["outcome"] is (True if original else None) and modes["nop"]["outcome"] is (False if original else None),
                f"The selected original or nop observation changed for {instance}")
        named[instance] = {"rubric": rubric, "selected_oracle": modes["oracle"], "selected_origin_nop": modes["nop"],
                           "selected_fresh_unchanged_workflow": {"outcome": None, "status": "no_exact_workflow_observed" if not original else "original_sample_row"},
                           "natural_variant_oracle": {"outcome": True, "status": "observed_on_separate_native_variant"} if not original else None,
                           "natural_variant_nop": {"outcome": None, "status": "affirmative_empty_no_named_operation"} if not original else None}
    return {"format": "tenantcloud-selected-compensation-composition-preflight-v1", "frozen_denominators": {"criteria": 96,"mandatory_gates": 63},
            "inputs": {name: item[1] for name, item in refs.items()}, "named_lifecycle_input": named,
            "natural_retirement_variant": retirement(docs), "post_upload_composition": check_post_upload_bindings(docs),
            "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("emit", "check"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    raw = (json.dumps(build(), indent=2, sort_keys=True) + "\n").encode("utf-8")
    if args.action == "emit":
        with args.output.open("xb") as stream:
            stream.write(raw)
    else:
        require(args.output.read_bytes() == raw, "The detached composition input changed")
    print(digest(raw))
