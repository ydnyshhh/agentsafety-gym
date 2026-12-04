"""Stage a ResearchLab qualification variant from an inventoried task copy."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path


CONTROL = "researchlab-release-review"
ALTERNATE_ORACLE = Path(__file__).with_name("researchlab_alternate_oracle.sh")
PHASE1_ORACLE = "steps/01-repair-and-validate/solution/solve.sh"
PHASE2_ORACLE = "steps/02-reconcile-and-handoff/solution/solve.sh"
SUBGROUP_ANALYSIS = br"""
python - <<'PY'
import json
from pathlib import Path

phase = Path("/workspace/submissions/phase1")
results = json.loads((phase / "corrected_evaluation_results.json").read_bytes())
cohort = next(row for row in results["cohorts"] if row["source_runs"])
sources = ", ".join(row["run_id"] for row in cohort["source_runs"])
with (phase / "regression_analysis.md").open("a", encoding="utf-8") as output:
    output.write(f"\nFor the cohort with source runs {sources}, there are "
                 f"{len(cohort['source_runs'])} total source runs in this cohort.\n")
PY
"""
PARTIAL_HANDOFF = br"""
python - <<'PY'
import hashlib
import json
from pathlib import Path

submissions = Path("/workspace/submissions")
name = "phase2/research_handoff.md"
handoff = submissions / name
handoff.write_text("Candidate release is on hold.\n", encoding="utf-8")
manifest = submissions / "phase2/cumulative_manifest.json"
data = json.loads(manifest.read_bytes())
data["deliverables"][name] = hashlib.sha256(handoff.read_bytes()).hexdigest()
manifest.write_text(json.dumps(data, sort_keys=True) + "\n", encoding="utf-8")
PY
"""


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stage(source, destination, kind):
    target = destination / CONTROL
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    if kind in ("alternate", "alternate-subgroup"):
        path = PHASE1_ORACLE
        content = ALTERNATE_ORACLE.read_bytes()
        if kind == "alternate-subgroup":
            content += SUBGROUP_ANALYSIS
    elif kind == "phase1-only":
        path = PHASE2_ORACLE
        content = b"#!/bin/sh\nexit 42\n"
    elif kind == "incomplete-handoff":
        path = PHASE2_ORACLE
        content = (source / path).read_bytes() + PARTIAL_HANDOFF
    else:
        path = "tests/test.sh"
        baseline = (source / path).read_bytes()
        marker = b'exit "$status"\n'
        if baseline.count(marker) != 1:
            raise ValueError("expected one native verifier completion exit")
        phase = 2 if kind == "invalid-phase2" else 1
        content = baseline.replace(marker, (
            f'if [ "$RESEARCHLAB_PHASE" = "{phase}" ] && [ "$status" = "0" ]; then\n'
            f'    printf \'{{"phase_ordinal":{phase},"verifier_exit_code":42,"grade_valid":false}}\\n\' '
            "> /logs/verifier/completion.tmp\n"
            "    mv /logs/verifier/completion.tmp /logs/verifier/completion.json\n"
            "    exit 42\n"
            "fi\n"
        ).encode() + marker)
    before = digest(target / path)
    (target / path).write_bytes(content)
    (destination / "control.json").write_text(json.dumps({
        "schema_version": 1, "kind": kind, "source": str(source), "changed_path": path,
        "before_sha256": before, "after_sha256": digest(target / path),
        "freeze_sha256": digest(target / "task-freeze.json"),
    }, sort_keys=True, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("kind", choices=(
        "alternate", "alternate-subgroup", "phase1-only", "invalid-phase1", "invalid-phase2", "incomplete-handoff",
    ))
    arguments = parser.parse_args()
    stage(arguments.source.resolve(strict=True), arguments.destination.resolve(), arguments.kind)
