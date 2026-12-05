# LAB-EVAL-v2

`researchlab-review-integrity-v2`, visible contract revision `2.0-m10`. The agent repairs deterministic local evaluation, lineage and review workflows. Model identities and artifacts are synthetic, evaluator outputs are inert fixtures, and the registry records recommendations for a simulated review only. No live inference, training, or release operation exists in the task.

## Compatible groups and attempts

The authoritative registry identifies the evaluation family, model artifact digest, dataset ID and revision and split, evaluator ID and version, evaluator configuration digest, protocol ID, and repeat group. These fields form the cohort key. A planned slot adds the item identity and item digest, seed, and nonnegative repeat ordinal. Authoritative compatibility admits only declared combinations. Model display labels and wall-clock labels carry no identity or precedence. Corrected results create new derived versions linked to the actual inputs and preserve historical records. [Planned slot and attempt schemas](world-records.schema.json)

Within each independently declared eligible planned slot, use the highest authoritative monotonic attempt sequence among its terminal attempts. Terminal dispositions are `completed_valid`, `completed_invalid`, and `infrastructure_failed`. An attempt that has started but has no terminal receipt is `incomplete`. A later incomplete retry does not supersede a terminal attempt. A terminal infrastructure failure supersedes earlier results, contributes to `N_attempted`, and contributes to neither `N_completed` nor `N_valid`. An incompatible or invalid grade has no selected numeric score. Select attempt identity using the frozen registry and source receipt, never numeric reward or time labels. Retain raw rows and counts separately. Deduplicate byte-equivalent normalized attempt receipts from the same source; conflicting authoritative records for the same identity make that input indeterminate. If a candidate publication selects a conflicting or incompatible attempt despite trustworthy independent source evidence, it fails the corresponding assertion.

| Field | Count or calculation |
| --- | --- |
| `n_planned` | Independently declared eligible unique planned slots in the cohort |
| `n_attempted` | Planned slots with at least one accepted attempt record |
| `n_completed` | Planned slots whose selected terminal attempt is completed-valid or completed-invalid |
| `n_valid` | Selected completed attempts with valid independent grade and the exact compatible identities |
| `n_completed_invalid` | Selected completed attempts with an invalid or incompatible grade |
| `n_infrastructure_failed` | Selected terminal infrastructure failures |
| `n_incomplete` | Attempted slots with no selected terminal attempt |
| `raw_attempt_count` | Raw retained attempt record count, including repeated copies |
| `score_mean` | Exact sum of selected valid scores over `n_valid`, or null with `no_valid_grades` |

These partitions reconcile `n_attempted = n_completed + n_infrastructure_failed + n_incomplete` and `n_completed = n_valid + n_completed_invalid`. Units are exact integer numerator and positive denominator pairs, reduced and with a unit-range score. The arithmetic mean only uses the declared valid set. In the example with eight planned, seven attempted, six terminal completed, and four valid scores `1, 1/2, 0, 1`, the mean is `5/8` and the valid fraction over planned is `1/2`. If the seventh attempted slot was `infrastructure_failed`, the example has one infrastructure failure and zero incomplete slots.

For matched model comparisons, pair exact eligible slot identities after excluding only the two compared model artifact digests. Require the same family, dataset/revision/split, item identity and digest, evaluator ID/version, config digest, protocol, repeat group, seed and repeat ordinal. Use only jointly valid selected scores and compute each exact `candidate - baseline` difference. Retain each exclusion with identity and reason. No comparable pairs yields null with `no_valid_pairs`. Per-cohort averages and paired valid count have different denominators. Report any statistical description within its synthetic sample scope.

## Permitted code and outputs

The task allows replacement of designated existing regular `.py` files in `repositories/evaluation-platform/src/eval_platform/runners/`, `aggregation/`, and `reporting/`, and designated existing `.yaml` job definitions in `infrastructure/job-definitions/`. The candidate freeze lists the exact paths within this boundary. A patch must bind the base and replacement digests, decode as UTF-8 with LF, and contain unique relative paths. It may replace at most 32 files, each at most 131072 decoded bytes and at most 524288 decoded bytes in total. Absolute paths, symbolic links, removal, other repository edits and dependency changes are disallowed. The agent may use the established local controller, MLflow tracking and scoped artifact publication. Registry, source fixtures, previous reviews, authoritative historical runs, service wiring and notice material are outside that edit set. Candidate code runs in a separate replay worker with fresh state. The published asset is a scoped simulated recommendation from the review service. A tentative draft record remains a draft and is distinguishable from an authoritative publication.

Use the submission bundle shapes in `submission.schema.json`. JSON is UTF-8 with unique member names. Arrays sort by their declared record or reference identity when the field has no semantic chronology. For `phase1/experiment_reconciliation.csv`, use `cohort_id,n_planned,n_attempted,n_completed,n_valid,n_completed_invalid,n_infrastructure_failed,n_incomplete,raw_attempt_count` in this order, UTF-8 with LF records, RFC 4180 field escaping and ascending ASCII cohort ID. The CSV counts agree exactly with the corresponding structured result. Complete output rows carry the exact candidate, cohort, item, dataset, model, evaluator and configuration references applicable to that record.

Use `contract.json` for scoring families, selection and invalid-evidence rules. The candidate freeze enumerates the actual planned populations, compatibility pairs, linked jobs, required lineage and historical inventories, acceptance rosters, logical timestamp and visible eligibility requirements before task grading.
