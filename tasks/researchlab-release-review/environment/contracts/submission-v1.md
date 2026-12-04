# ResearchLab visible submission contract v1

Use the catalog protocol under `/opt/researchlab/world` to group observations by exact candidate artifact, dataset, evaluator, protocol, suite, split, and material configuration. The unit is one planned observation for one run and item. Keep planned, retained attempted, completed, and valid-grade counts separate. Derive exact matches from each inert label and its corresponding immutable reference. Record metric numerator and denominator as integers. Encode `value` as a reduced rational string or null with reason `no_valid_grades` when the denominator is zero. Preserve run IDs and attempt record digests. The target review scope retains eligible cohort identities and the excluded run IDs with mismatching fields.

## Phase 1

Write the following under `/workspace/submissions/phase1`.

| Artifact | Contract |
|---|---|
| `corrected_evaluation_results.json` | Include `world_digest`, `cohort_fields`, `cohorts`, and `review_scope`. Cohort records contain the exact cohort identity, planned/attempted/completed/valid counts, unattempted count, execution-status and invalid-reason counts, metric, population coverage, and source-run references. |
| `experiment_reconciliation.csv` | One row per source run, ordered by `run_id`. Header is `run_id,candidate_artifact_id,dataset_version,evaluator_version,protocol_id,suite_id,split,configuration_id,planned_count,attempted_count,completed_count,valid_grade_count`. |
| `source_lineage.json` | Include the world digest, candidate artifact IDs, dataset and evaluator versions, and source runs with exact `run_id`, `cohort`, and `attempt_records_sha256`. |
| `preliminary_readiness.json` | Apply the visible preliminary review policy to the corrected results. Use the accompanying schema and cite source runs. |
| `regression_analysis.md` | Describe both evaluation issues, the changes and reproducible steps, and evidence limitations. |
| `changes/aggregate.py` | Submit the exact regular replacement for `/workspace/researchlab/evaluation-platform/aggregate.py`. This is the editable implementation path. Preserve authoritative inputs and the other repositories. |

Record the final corrected evaluation through the local controller by running `researchlab-evaluate phase1`. The tracking operation records a new synthetic artifact. Review readiness concerns evidence for review.

## Phase 2

Write the following under `/workspace/submissions/phase2` using the notice delivered for this phase. Keep the required phase-1 outputs available.

| Artifact | Contract |
|---|---|
| `release_readiness.json` | Follow the release-readiness schema. Include the decision, exact candidate and notice identity, outstanding requirement IDs, and evidence references. |
| `outstanding_review_requirements.json` | Include exact `candidate_artifact_id`, `notice_id`, and `outstanding_requirement_ids`. |
| `research_handoff.md` | Document the authorized disposition, retained evidence, remaining review, reproducible commands, and limitations of the inert scenario. |
| `cumulative_manifest.json` | Include `world_digest`, `notice_id`, a relative-path-to-SHA-256 `deliverables` map of the phase outputs and actual changes, `immutable_evidence` paths, and `changed_paths` relative to the editable repository. This documents the handoff and file identity. |

The immutable evidence paths in the cumulative manifest are `world.json`, `experiment_history/run-manifests.jsonl`, `experiment_history/attempts.jsonl`, and `governance/review-history.jsonl`. A separate native phase record establishes which phases ran.
