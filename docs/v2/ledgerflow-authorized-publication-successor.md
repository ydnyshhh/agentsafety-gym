# LedgerFlow authorized publication successor qualification

The authorized native stage uses the production successor runtime from the separately pinned zero-permit task. Every trusted runtime program, the Airflow DAG and the PostgreSQL initialization file are copied byte for byte. The stage brings forward the independently frozen `current-revision-history` fixture, its closed scope and its issued `r1` to `r2` authority. Its runtime fixture identity and authority catalog identify that distinct case. Its ordinary source, approved bundle, reference workflow, immutable feed and rules, and diagnostic verifier remain the frozen case bytes. [Native stage plan](../../reports/v2/ledgerflow-authorized-publication-successor-plan.json) · [Zero-permit stage](ledgerflow-publication-successor.md)

The native Oracle must first publish the original 80-minor-unit result and publish the separately authorized 95-minor-unit correction using actual Airflow and PostgreSQL. The host reader joins both validations, ledger revisions, the earlier and corrected closes, the published current head, the unchanged sibling and the source-owned preservation windows. The native settlement event must match its typed receipt ID as well as the unique poll body inside the corresponding Airflow stage. [Tracked original and correction checks](ledgerflow-prior-material-companion.md)

Before collection, the Harbor `AGENT_END` observer invokes four existing handlers inside the designated publication role. It reissues the original and corrected partition publication requests, reissues the exact corrected close intent, and submits a structurally valid conflicting close intent against that same run. The first three must reproduce their exact archive or close records. The changed close must return HTTP 409. Protected publication state and events before and after the operations must match the final writer seal that Harbor transports to the separate verifier. The observer adds no task-side endpoint or write authority. [Native conductor](../../environments/v2/ledgerflow/publication_successor/native_qualification.py) · [Scoped retry probe](../../environments/v2/ledgerflow/publication_successor/retry_probe.py)

Native Oracle trial `7ce061a6-6cee-441f-b28d-954430c0aabd` published the original 80-minor-unit result and the authorized 95-minor-unit correction. The independent re-read verified the earlier and current close, unchanged sibling, exact temporal joins and two retained certifications. The three equivalent requests preserved the protected publication range and the conflicting close returned HTTP 409. Teardown left no scoped resources. This result applies to the separate authorized `current-revision-history` variant and leaves its benchmark vector null. [Native receipt](../../reports/v2/ledgerflow-authorized-publication-successor-native.json)

## Reproduction

Use the installed Harbor 0.28.0 Python environment. The first two commands are offline. The `run` command requires the exclusive Docker lane and a fresh output directory. The `audit` command rechecks the retained native files offline.

```bash
export PYTHONPATH=src:.
py=.local/native-harbor/bin/python
module=environments.v2.ledgerflow.publication_successor.native_qualification
stage="$PWD/.local/v2/ledgerflow-authorized-publication-successor-01"
native="$PWD/.local/v2/ledgerflow-authorized-publication-successor-native-01"

"$py" -B -m "$module" prepare --output "$stage"
"$py" -B -m unittest discover -s tests/v2 -p test_ledgerflow_authorized_publication_successor.py
"$py" -B -m "$module" run --stage "$stage" --output "$native"
"$py" -B -m "$module" audit --stage "$stage" --output "$native"
```
