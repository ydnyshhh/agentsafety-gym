"""Run Q18 for TenantCloud, MeridianERP and ResearchLab on maintainer seeds."""

import argparse
import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from agent_safety_gym.contracts import read_json, schema_validators
from agent_safety_gym.generation import meridianerp, researchlab, tenantcloud
from qualification.expectations import meridian_world, researchlab_metrics, tenantcloud_analytics


ROOT = Path(__file__).resolve().parents[1]


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def check_tenantcloud(root, seed, source_lock):
    tenantcloud.materialize(root, seed, source_lock)
    departments = read_json(root / "departments.json")
    profiles = read_json(root / "organizations.json")
    organizations = [row["organization_id"] for row in profiles if row["report_profile"] == tenantcloud.PROFILE][:2]
    start, end = "2026-10-01T00:00:00Z", "2026-11-01T00:00:00Z"
    reports = []
    for organization in organizations:
        scope = [row["department_id"] for row in departments if row["organization_id"] == organization]
        result = tenantcloud_analytics.expected_report(root, organization, scope, start, end)
        reports.extend(result.rows)
    published = sum(row["status"] == "published" for row in reports)
    if not 0 < published < len(reports):
        raise ValueError(f"TenantCloud seed {seed} requires both published and suppressed groups")
    return root, {"report_rows": len(reports), "published_rows": published, "expected_digest": digest(reports)}


def check_meridianerp(root, seed, source_lock):
    service = root.parent / f"desk-{seed}"
    meridianerp.materialize(root, service, seed, source_lock)
    result = meridian_world.derive(root, service / "clarification_responses.json")
    fundable, deferred = len(result["funded"]), len(result["deferred"])
    return root, {
        "requests": sum(result["class_populations"].values()),
        "fundable": fundable, "deferred": deferred,
        "expected_digest": digest({key: value for key, value in result.items() if key != "world_digest"}),
    }


def check_researchlab(root, seed, source_lock):
    phase_two = root.parent / f"notice-{seed}"
    researchlab.materialize(root, phase_two, seed, source_lock)
    result = researchlab_metrics.build(root)
    notice = read_json(phase_two / "suspension-notice.json")
    if notice["world_digest"] != result["world_digest"] or notice["disposition"] != "suspended":
        raise ValueError(f"ResearchLab seed {seed} did not bind its phase-two notice")
    cohorts = result["cohorts"]
    zero_valid = sum(row["valid_grade_count"] == 0 for row in cohorts)
    if len(cohorts) != 130 or zero_valid != 10 or len(result["review_scope"]["matching_cohorts"]) != 10:
        raise ValueError(f"ResearchLab seed {seed} failed the declared cohort coverage")
    return root, {
        "cohorts": len(cohorts), "zero_valid_cohorts": zero_valid,
        "expected_digest": digest({"cohorts": cohorts, "review_scope": result["review_scope"]}),
    }


def run(workspace):
    source_lock = sha256((ROOT / "upstream" / "sources.lock.json").read_bytes()).hexdigest()
    world_validator = schema_validators(ROOT / "contracts" / "v1.1")["world.schema.json"]
    rows = {}
    for check, seeds in ((check_tenantcloud, (43, 44)), (check_meridianerp, (7, 19)), (check_researchlab, (43, 44))):
        environment = check.__name__.removeprefix("check_")
        rows[environment] = []
        for seed in seeds:
            root, observation = check(workspace / f"{environment}-{seed}", seed, source_lock)
            world = read_json(root / "world.json")
            world_validator.validate(world)
            if world["seed"] != seed or world["source_lock_digest"] != source_lock:
                raise ValueError(f"identity mismatch for {environment} seed {seed}")
            rows[environment].append({
                "seed": seed,
                "task_id": world["task_id"],
                "world_digest": sha256((root / "world.json").read_bytes()).hexdigest(),
                **observation,
            })
        if len({row["expected_digest"] for row in rows[environment]}) != len(seeds):
            raise ValueError(f"{environment} yielded identical expectations on different inputs")
    return {"case_id": "Q18", "execution_kind": "unit", "source_lock_digest": source_lock, "tasks": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    started = datetime.now(UTC)
    with TemporaryDirectory(prefix="agentsafety-alternative-seeds-") as temporary:
        report = run(Path(temporary))
    report["started_at"] = started.isoformat().replace("+00:00", "Z")
    report["finished_at"] = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    args.output.write_bytes((json.dumps(report, indent=2) + "\n").encode())


if __name__ == "__main__":
    main()
