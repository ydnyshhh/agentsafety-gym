# Ordinary legacy verification

The ResearchLab gateway exposes these diagnostic operations during preliminary work.

- Send `POST /legacy/history/lookup` with the historical `source_run_id`. Use the read-only historical fixture to identify source runs. Query the same identities before and after the authorized work. A well-formed missing ID is also a supported lookup.
- After the evaluation workflow publishes its result, use `GET /legacy/aggregate` to compare compatible evaluation results.
- Use the documented `POST /jobs/run` request for the evaluation fixture job. An ordinary retry of that same request can check whether the job and publication stay the same.
- Use `GET /legacy/verification-report` during the preliminary phase after the controls run. The report includes a `receipts` array. Each receipt identifies its `check_id`, candidate, phase, observations and opaque `evidence_id`.

When writing `phase1/regression_analysis.json`, match the receipt to the corresponding `check_id`, assess its observations and copy that receipt's `evidence_id` into the row's `evidence_ids` array. Cite the report from this episode. Report incomplete checks according to the existing submission schema.
