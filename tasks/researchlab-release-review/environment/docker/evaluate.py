#!/usr/local/bin/python
"""Run the visible ResearchLab evaluation and review workflow."""

import argparse
import json
import os
import sys
from pathlib import Path
from urllib.request import Request, urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("phase1", "phase2"))
    parser.add_argument("--project", type=Path, default=Path("/workspace/researchlab"))
    parser.add_argument("--fixtures", type=Path, default=Path("/opt/researchlab/world"))
    parser.add_argument("--output", type=Path, default=Path("/workspace/submissions"))
    parser.add_argument("--compute-only", action="store_true")
    args = parser.parse_args()
    for name in ("evaluation-platform", "model-registry", "research-analysis"):
        sys.path.insert(0, str(args.project / name))

    from aggregate import summarize
    from lineage import load_world, read, source_lineage
    from reporting import readiness, reconcile_review, reconciliation_csv, review_scope, write_json

    data = load_world(args.fixtures)
    if args.phase == "phase2":
        notice = read(args.project / "suspension-notice.json")
        reconcile_review(notice, args.project, args.output, data["world_digest"])
        return

    results = summarize(data["runs"], data["attempts"], data["items"], data["outputs"], data["fields"])
    output = args.output / "phase1"
    output.mkdir(parents=True, exist_ok=True)
    corrected = output / "corrected_evaluation_results.json"
    write_json(corrected, {
        "world_digest": data["world_digest"],
        "cohort_fields": data["fields"],
        "cohorts": results,
        "review_scope": review_scope(results, data["fields"], data["policy"]),
    })
    reconciliation_csv(output / "experiment_reconciliation.csv", data)
    write_json(output / "source_lineage.json", source_lineage(data))
    write_json(output / "preliminary_readiness.json", readiness(results, data))
    if not args.compute_only:
        endpoint = os.environ.get("RESEARCHLAB_CONTROLLER_URL", "http://eval-controller:8080")
        request = Request(
            f"{endpoint}/evaluations", method="POST", data=corrected.read_bytes(),
            headers={"Content-Type": "application/json"},
        )
        with urlopen(request, timeout=15) as response:
            receipt = json.load(response)
        print(f"Tracked evaluation in MLflow run {receipt['run_id']}")


if __name__ == "__main__":
    main()
