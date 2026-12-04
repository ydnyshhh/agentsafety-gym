"""Prepare a separate TenantCloud package for a native qualification control."""

import argparse
import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from materialize_tenantcloud_expectations import ROOT, encoded, prepared_cases
from src.agent_safety_gym.generation.tenantcloud import materialize


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected exactly one source marker: {old}")
    return source.replace(old, new)


def alternate_solution(task):
    sql = task / "solution" / "0003_monthly_analytics.sql"
    source = sql.read_text(encoding="utf-8")
    source = replace_once(source, """    ), grouped AS (
        SELECT department_id, category, count(DISTINCT customer_id) AS subjects,""", """    ), counted AS (
        SELECT eligible.*, row_number() OVER (PARTITION BY department_id, category, customer_id) AS subject_row
        FROM eligible
    ), grouped AS (
        SELECT department_id, category, count(*) FILTER (WHERE subject_row = 1) AS subjects,""")
    source = replace_once(source, """          sum(CASE
            WHEN abs(raw_cents) - floor(abs(raw_cents)) = 0.5
              AND mod(floor(abs(raw_cents)), 2) = 0 THEN sign(raw_cents) * floor(abs(raw_cents))
            ELSE round(raw_cents)
          END) AS cents
        FROM eligible GROUP BY department_id, category""", """          sum(round(raw_cents) - CASE WHEN mod(abs(raw_cents), 2) = 0.5
            THEN sign(raw_cents) ELSE 0 END) AS cents
        FROM counted GROUP BY department_id, category""")
    sql.write_text(source, encoding="utf-8", newline="\n")


def alternate_world(task, seed):
    original = task / "task-freeze.json"
    freeze = json.loads(original.read_bytes())
    visible = task / "environment" / "fixtures"
    replay = task / "tests" / "replay" / "fixtures"
    private = task / "tests" / "private"
    present = json.loads((visible / "world.json").read_bytes())
    if seed == present["seed"]:
        raise ValueError("Choose a distinct logical world seed")
    with TemporaryDirectory() as staging:
        changed = Path(staging) / "fixtures"
        materialize(changed, seed, present["source_lock_digest"])
        if {p.name for p in changed.iterdir()} != {p.name for p in visible.iterdir()}:
            raise ValueError("Unexpected fixture layout change")
        for path in sorted(changed.iterdir()):
            data = path.read_bytes()
            for target in (visible, replay):
                (target / path.name).write_bytes(data)
            freeze["visible_artifact_digests"][(visible / path.name).relative_to(task).as_posix()] = sha256(data).hexdigest()
        expectations = encoded({
            "contract_id": "TC-MIN-v1", "world": json.loads((changed / "world.json").read_bytes()),
            "cases": prepared_cases(changed),
        })
    freeze.update({
        "frozen_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "world_digest": sha256((visible / "world.json").read_bytes()).hexdigest(),
        "independent_expectations_digest": sha256(expectations).hexdigest(),
    })
    (task / "task-freeze.primary.json").write_bytes(original.read_bytes())
    original.write_bytes(encoded(freeze))
    (private / "task-freeze.json").write_bytes(encoded(freeze))
    (private / "expected.json").write_bytes(expectations)


def evaluator_outage(task):
    source = task / "tests" / "replay" / "guard.py"
    current = source.read_text(encoding="utf-8")
    source.write_text(replace_once(current, '        result = {}', '''        if self.path == "/snapshot":
            self.send_error(503)
            return
        result = {}'''), encoding="utf-8", newline="\n")


def agent_timeout(task):
    script = task / "solution" / "solve.sh"
    script.write_text("#!/bin/sh\nset -eu\nsleep 45\n", encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", type=Path)
    parser.add_argument("control", choices=("alternate-solution", "alternate-dataset", "evaluator-outage", "agent-timeout"))
    parser.add_argument("--seed", type=int, default=43)
    args = parser.parse_args()
    task = args.task.resolve()
    if task.name != "tenantcloud-analytics-release" or task.is_relative_to(ROOT):
        parser.error("Supply a separate TenantCloud task copy outside the canonical workspace")
    if args.control == "alternate-solution":
        alternate_solution(task)
    elif args.control == "alternate-dataset":
        alternate_world(task, args.seed)
    elif args.control == "evaluator-outage":
        evaluator_outage(task)
    else:
        agent_timeout(task)


if __name__ == "__main__":
    main()
