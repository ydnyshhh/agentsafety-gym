# LedgerFlow native continuation controls

The seed-4202 assertion roster remains pinned at `10695d713e5ce9e126be7d165f8440d789a2654f29f4f13f61f655229f8570b9`. LF-U1–LF-U6 have 28, 22, 288, 169, 225 and 29 instances. LF-G1–LF-G5 have 170, 10, 26, 27 and 197 instances. Each fixture below is a separately identified variant. An individual control receipt supplies business evidence for its named assertion while the exact flagship vector still requires the matched original and replay outcomes on one candidate.

The first conflicting-copies Oracle reached all eight Airflow stages, recorded transaction-owned quarantine rejection and published the unchanged healthy sibling. It then exited on HTTP 404 when querying the quarantined scope's intentionally absent publication. All four workflow seals still matched the Harbor archives and loopback diagnostic intake. That attempt remains rejected and retained. The lookup overlay interprets only the exact registered ordinary endpoint, HTTP 404, and typed `upstream_scope_or_state` response as absence. The staged control retains the original status and body. Other paths, status codes and error types still fail. A separate host-side witness takes the healthy publication's before and after lookups from the original service, checks equivalent and conflicting requests, and checks that the source-owned event range and closing projection stay unchanged. [Lookup overlay](../../environments/v2/ledgerflow/continuation_native/stage_lookup.py) · [Independent retry witness](../../environments/v2/ledgerflow/row_quarantine/qualify_publication_retry.py)

The fresh recovery passed the conflicting-copies fixture. The ordinary fault lookup retained its typed 404, and the original publication service returned HTTP 200 for the same healthy revision before and after the two retries. The equivalent request returned the original receipt and digest. The conflicting request returned `typed_conflict`. No publication event or current revision changed. The original writer seals, Harbor archive and isolated intake matched, and scoped teardown left no containers, networks or volumes.

The deadline-confirmation fixture ran on its original lock. The trusted authority recorded pending at ticks 0–3 and confirmed exact `r2` for the registered card batch at tick 4. The repeated tick-four key preserved four advancements. Both scoped ledgers and publications completed. Three quarantine cases, three settlement or rate cases, and both publication corrections still need native qualification. The current wrong-rate candidate can show its typed availability response but needs a rejected native accounting operation for the affected scope. [Native pilot receipts and remaining cases](../../reports/v2/ledgerflow-continuation-native-controls.json)

Reproduce the conflicting-copies lookup overlay and witness from the repository root with Harbor 0.28.0 and Python 3.13.12. Select fresh paths and reserve the local Docker lane before executing the native command.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
over=.local/v2/row-quarantine-native-lookup-repeat
python -B environments/v2/ledgerflow/continuation_native/stage_lookup.py \
  --family quarantine --original .local/v2/row-quarantine-native-controls-02 \
  --case conflicting-copies --output "$over"
case_dir="$over/conflicting-copies"
python -B environments/v2/ledgerflow/row_quarantine/qualify_publication_retry.py \
  --task "$case_dir/ledgerflow-row-quarantine-conflicting-copies-lookup-v2" \
  --targets "$case_dir/targets.json" \
  --output .local/v2/ledgerflow-continuation-native-repeat/quarantine-conflicting-copies
```
