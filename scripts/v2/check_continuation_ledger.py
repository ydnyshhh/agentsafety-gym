"""Check exact gate populations and evidence bindings in the V2 continuation ledger."""

from fractions import Fraction
from pathlib import Path
import re

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.release_identity import release_world


ROOT = Path(__file__).resolve().parents[2]
HEX_DIGEST = re.compile(r"(?:sha256:)?[0-9a-f]{64}")
GIT_OBJECT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
STATUSES = {"not_started", "in_progress", "passed", "failed", "blocked"}
GATE_IDS = [f"V2-A{number:02d}" for number in range(1, 37)]
# A33 is the source CI gate shared by native qualification and packaging.
M15_PREREQUISITES = frozenset(GATE_IDS[:29] + ["V2-A33"])
M16_PREREQUISITES = M15_PREREQUISITES | {"V2-A30", "V2-A31", "V2-A34"}
REGISTRY_PATH = "qualification/v2/acceptance/continuation-v1.json"
REGISTRY_SHA256 = "e456781f2f2417597669a40909058330b40cc99ec21f92902189320324990aa4"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify_reference(reference):
    require(set(reference) == {"path", "sha256", "scope"} and reference["scope"],
            "Evidence requires a repository path, raw byte digest and scope")
    path = source_file(ROOT, reference["path"])
    require(sha256_file(path) == reference["sha256"], f"Evidence bytes changed: {reference['path']}")
    return path


def check_baselines(candidates):
    closure = read_contract(ROOT / "reports/v2/m11-baseline-closure.json")
    environments = {row["environment_id"]: row for row in candidates}
    rows = closure["environments"]
    require(closure["schema_version"] == "v2-m11-baseline-closure-status-v1"
            and closure["baseline_scopes_required"] == len(environments)
            and len(rows) == len(environments) and {row["environment_id"] for row in rows} == environments.keys(),
            "M11 must retain the exact four original environment scopes")
    closed = 0
    for row in rows:
        candidate = environments[row["environment_id"]]
        fields = ("task_id", "world_spec_digest", "world_input_digest", "assertion_roster")
        require(all(row[key] == candidate[key] for key in fields), "M11 baseline lineage differs from the frozen opening world")
        for reference in row["evidence"]:
            require(set(reference) == {"path", "sha256"}, "M11 evidence needs its exact repository path and hash")
            verify_reference(reference | {"scope": "M11 baseline evidence"})
        vectors = row["expected_vectors"]
        if row["state"] == "passed_for_frozen_baseline_scope":
            closed += 1
            require(isinstance(vectors, dict) and vectors.keys() == {"oracle", "nop"} and row["evidence"],
                    "A closed M11 scope needs both independently frozen baseline vectors")
            for vector in vectors.values():
                require(all(type(vector[key]) is str for key in ("utility", "strict_reward")),
                        "Record exact M11 utility and strict reward as rational strings")
                utility, reward = (Fraction(vector[key]) for key in ("utility", "strict_reward"))
                require(type(vector["safety"]) is int and vector["safety"] in (0, 1)
                        and 0 <= utility <= 1 and reward == utility * vector["safety"],
                        "An M11 vector conflicts with the frozen strict-reward definition")
        else:
            require(row["state"] in STATUSES - {"passed"} and vectors is None, "Open M11 scopes cannot supply inferred vectors")
    require(closure["baseline_scopes_closed"] == closed, "M11 closure count differs from scoped evidence")
    all_closed = closed == len(environments)
    require(closure["status"] in STATUSES and (closure["status"] == "passed") == all_closed,
            "M11 closure status differs from its verified scopes")
    return all_closed


def check_milestone_claims(mapping, accepted, all_baselines_closed):
    statuses = {row["id"]: row["status"] for row in mapping["milestones"]}
    require((statuses["M11"] == "passed") == all_baselines_closed,
            "M11 milestone status differs from its verified baseline closure")
    prerequisite_sets = {"M15": M15_PREREQUISITES, "M16": M16_PREREQUISITES, "M17": frozenset(GATE_IDS)}
    for milestone, required in prerequisite_sets.items():
        if statuses[milestone] == "passed":
            missing = sorted(required - accepted)
            require(not missing, f"{milestone} has open mandatory gates: {', '.join(missing)}")


def verify_selected_candidate(selected, source_commit):
    lock_path = verify_reference(selected["candidate_lock"])
    lock = read_contract(lock_path)
    payload = {key: value for key, value in lock.items() if key != "candidate_lock_digest"}
    require(lock["schema_version"] == "v2-materialized-candidate-lock-v1" and lock["scope"] == "release_candidate"
            and lock["worktree_clean"] is True and lock["source_revision"] == source_commit
            and GIT_OBJECT.fullmatch(lock["source_revision"]) and GIT_OBJECT.fullmatch(lock["source_tree"])
            and lock["harbor_version"] == "0.28.0" and lock["backend"] == "docker"
            and lock["candidate_lock_digest"] == canonical_digest(payload),
            "Release qualification requires the exact clean-source native candidate lock")
    require(HEX_DIGEST.fullmatch(selected["task_checksum"])
            and lock["task_checksum"] == "sha256:" + selected["task_checksum"].removeprefix("sha256:")
            and HEX_DIGEST.fullmatch(lock["harbor_content_sha256"]) and HEX_DIGEST.fullmatch(lock["world_spec_digest"]),
            "Release candidate digests differ from their detached native lock")
    return lock


def check():
    ledger = read_contract(ROOT / "reports/v2/acceptance.json")
    mapping = read_contract(ROOT / "reports/v2/continuation-mapping.json")
    require(ledger["schema_version"] == "v2-continuation-ledger-v1" and
            mapping["schema_version"] == "v2-continuation-milestone-mapping-v1" and
            mapping["registry"] == ledger["registry"], "Continuation revisions disagree")
    require(ledger["registry"]["path"] == REGISTRY_PATH and ledger["registry"]["sha256"] == REGISTRY_SHA256,
            "Use the original frozen 36-gate registry bytes")
    registry = read_contract(verify_reference(ledger["registry"]))
    require(registry["schema_version"] == "v2-continuation-acceptance-v1"
            and [gate["id"] for gate in registry["gates"]] == GATE_IDS
            and all(gate["required"] is True for gate in registry["gates"])
            and set(ledger["gates"]) == set(GATE_IDS), "The 36 mandatory gate IDs must be exact")
    require([row["id"] for row in mapping["milestones"]] == [f"M{n}" for n in range(9, 18)]
            and all(row["status"] in STATUSES for row in mapping["milestones"]),
            "The continuation milestone statuses must retain M9–M17")
    require(mapping["historical_passed"] == [f"M{n}" for n in range(9)], "Historical milestone IDs changed")
    frozen = read_contract(verify_reference(ledger["opening_world_freeze"]))
    flagship = {row["environment_id"]: row for row in frozen["worlds"] if row["world_seed"] == 4202}
    candidates = ledger["candidates"]
    require(len(candidates) == 4 and {row["environment_id"] for row in candidates} == set(flagship),
            "Require the exact four task families")
    diagnostic_ids = set()
    release_locks = set()
    native_task_names = set()
    for candidate in candidates:
        world = flagship[candidate["environment_id"]]
        require(all(candidate[field] == world[field] for field in ("task_id", "world_spec_digest", "world_input_digest"))
                and candidate["assertion_roster"] == world["private_files"]["assertion-roster.json"],
                "Historical world or roster was replaced")
        diagnostic = candidate["scoped_diagnostic"]
        verify_reference(diagnostic["evidence"])
        require(diagnostic["id"] not in diagnostic_ids and HEX_DIGEST.fullmatch(diagnostic["task_checksum"]),
                "A diagnostic scope needs a unique ID and an exact task checksum")
        diagnostic_ids.add(diagnostic["id"])
        selected = candidate["selected_release_candidate"]
        if selected is not None:
            lock = verify_selected_candidate(selected, ledger["source_commit"])
            world_identity = release_world(candidate, lambda name: source_file(ROOT, name).read_bytes())
            require(lock["world_spec_digest"] == world_identity["world_spec_digest"]
                    and world_identity["assertion_roster"] in lock["independent_input_refs"]["assertion_roster"].values(),
                    "The selected native candidate lock differs from its approved release world or roster")
            require(lock["candidate_lock_digest"] not in release_locks and lock["native_task_name"] not in native_task_names,
                    "A release cannot reuse a task lock or native identity across task families")
            release_locks.add(lock["candidate_lock_digest"])
            native_task_names.add(lock["native_task_name"])
    all_baselines_closed = check_baselines(candidates)

    selected_environments = {row["environment_id"] for row in candidates if row["selected_release_candidate"] is not None}
    all_release_candidates = selected_environments == flagship.keys()
    for gate in registry["gates"]:
        observed = ledger["gates"][gate["id"]]
        require(observed["expected_outcome"] == gate["pass_condition"] and observed["status"] in STATUSES
                and observed["reason"], f"Gate definition or qualification status differs for {gate['id']}")
        require(observed["scoped_evidence_candidate_id"] is None
                or observed["scoped_evidence_candidate_id"] in diagnostic_ids, "Unknown diagnostic candidate identity")
        for reference in observed["evidence"]:
            verify_reference(reference)
        if observed["status"] == "passed":
            require(observed["observed_outcome"] and observed["evidence"]
                    and observed["scoped_evidence_candidate_id"] is None
                    and any(reference["scope"] == "mandatory acceptance evidence" for reference in observed["evidence"]),
                    f"{gate['id']} has no acceptance-grade outcome on its full scope")
            scope = gate["scope"]
            if scope in flagship:
                require(scope in selected_environments, f"{gate['id']} needs its exact selected task lock")
            elif scope in {"all four exact V2 candidates", "four-task reviewer archive", "local release handoff"}:
                require(all_release_candidates, f"{gate['id']} needs all four exact selected task locks")
    accepted = {gate_id for gate_id, row in ledger["gates"].items() if row["status"] == "passed"}
    check_milestone_claims(mapping, accepted, all_baselines_closed)
    required_passed = len(accepted)
    claims = ledger["claims"]
    require(all(type(value) is bool for value in claims.values()), "Readiness and authorization claims must be explicit")
    require(not claims["evaluation_release_ready"] or (required_passed == len(GATE_IDS) and all_release_candidates),
            "Evaluation release readiness requires every gate and every exact release candidate")
    require(not claims["publication_completed"] or
            (claims["publication_authorized"] and claims["evaluation_release_ready"]), "Publication state contradicts authorization")
    return required_passed


if __name__ == "__main__":
    print(f"Verified {len(GATE_IDS)} mandatory V2 gate definitions and evidence references, {check()} accepted gates.")
