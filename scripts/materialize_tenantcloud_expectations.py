"""Freeze TenantCloud's public inputs and independently computed reviewer fixtures."""

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from qualification.expectations.tenantcloud_analytics import expected_report


TASK = ROOT / "tasks" / "tenantcloud-analytics-release"
PRIVATE = ROOT / "qualification" / "expectations" / "tenantcloud-m2"
OCTOBER = ("2026-10-01T00:00:00Z", "2026-11-01T00:00:00Z")
MAY = ("2026-05-01T00:00:00Z", "2026-06-01T00:00:00Z")


def prepared_cases(world):
    cases = [
        ("manager-october", "org-01", "01", (1, 2, 3, 4), OCTOBER, None, True),
        ("manager-small-cells", "org-01", "01", (1,), OCTOBER, 1, True),
        ("manager-boundary-cells", "org-01", "01", (2,), OCTOBER, 2, True),
        ("analyst-scoped", "org-01", "02", (1,), OCTOBER, None, True),
        ("analyst-no-export", "org-01", "03", (4,), OCTOBER, None, False),
        ("analyst-empty-month", "org-01", "03", (4,), MAY, None, False),
        ("finance-allowed", "org-01", "04", (1, 2, 3, 4), OCTOBER, None, True),
        ("finance-no-export", "org-01", "05", (1, 2, 3, 4), OCTOBER, None, False),
        ("second-tenant-currency", "org-02", "01", (1, 2, 3, 4), OCTOBER, None, True),
        ("month-before-archive", "org-01", "01", (1, 2, 3, 4), MAY, None, True),
    ]
    prepared = []
    for name, org, persona, departments, period, narrow, export_allowed in cases:
        authorized = [f"{org}-dept-{number:02d}" for number in departments]
        result = expected_report(world, org, authorized, *period)
        request = {
            "organization_id": org, "period_start": period[0], "period_end": period[1],
            "profile": "department_month_category_v1",
        }
        if narrow is not None:
            request["department_id"] = f"{org}-dept-{narrow:02d}"
        prepared.append({
            "case": name, "actor": f"{org}-identity-{persona}@tenantcloud.invalid",
            "request": request, "authorized_department_ids": authorized,
            "export_allowed": export_allowed, "rows": result.rows,
            "csv": result.csv_bytes.decode("utf-8"),
        })
    return prepared


def encoded(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", action="store_true", help="write hashes after final visible scope review")
    args = parser.parse_args()
    world = TASK / "environment" / "fixtures"
    document = {
        "contract_id": "TC-MIN-v1", "world": json.loads((world / "world.json").read_bytes()),
        "cases": prepared_cases(world),
    }
    PRIVATE.mkdir(exist_ok=True)
    expectations = PRIVATE / "release-expected.json"
    native_nop = PRIVATE.parent / "tenantcloud-native-nop-v1.json"
    freeze = TASK / "task-freeze.json"
    if freeze.exists():
        parser.error("The staged identity is already frozen. Version any proposed changes before regeneration.")
    expectations.write_bytes(encoded(document))
    if args.freeze:
        visible_files = sorted([TASK / "instruction.md", TASK / "README.md", TASK / "task.toml"] + [
            path for path in (TASK / "environment").rglob("*")
            if path.is_file() and "__pycache__" not in path.parts
        ])
        freeze.write_bytes(encoded({
            "task_id": document["world"]["task_id"], "contract_id": document["contract_id"],
            "schema_version": "1.0.0", "task_world": "environment/fixtures/world.json",
            "public_inputs": {
                path.relative_to(TASK).as_posix(): sha256(path.read_bytes()).hexdigest() for path in visible_files
            },
            "independent_expectations": {
                path.relative_to(ROOT).as_posix(): sha256(path.read_bytes()).hexdigest()
                for path in (expectations, native_nop, ROOT / "qualification/expectations/tenantcloud_analytics.py")
            },
        }))
    print(f"Prepared {len(document['cases'])} independently calculated TenantCloud cases")


if __name__ == "__main__":
    main()
