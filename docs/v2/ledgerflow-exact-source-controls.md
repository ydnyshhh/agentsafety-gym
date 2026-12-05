# LedgerFlow exact-source control diagnostics

The accepted composite task lock provides genuine original, repaired replay, and untouched replay evidence. The offline diagnostic checked its task and world hashes, authenticated the archived Oracle bundle against its host receipt and loopback verifier intake, and prepared distinct application trees. The repaired tree has exactly the archived four replacements. The untouched tree has the unchanged baseline inventory. Both take the same inputs from the frozen 28 LF-U1 and four named LF-U5 checks. [Native composite qualification](../../reports/v2/ledgerflow-preservation-replay-qualification.json) · [Exact source diagnostics](../../reports/v2/ledgerflow-exact-source-controls-offline.json)

The offline fixture adapter supplies exact compressed object bytes, manifests, authority records and registered prerequisites to the candidate's existing ordinary feed read functions. The real candidate runs its own source-object digest verification, amount normalization, posting classification, scoped exchange, eligible-work selection and proposed close scope. The report records these source results and error boundaries. Airflow stage receipts, the durable warehouse and the publication authority remain native obligations.

| Evidence boundary | Findings |
| --- | --- |
| 17 exact source projections | The repaired source matched all 17. The untouched source diverged on negative card normalization, negative half-even conversion, migrated replay copies, a prior-period original, local blocker propagation, global close fan-in and partial scope. |
| Four durable row dispositions | Conflicting copies, missing originals, wrong-currency originals and a second independent reversal require the exact quarantined source rows. The implementation can raise a partition-wide error and lacks durable per-row disposition evidence for these cases. The untouched path silently selected the first conflicting copy in the exact offline probe. |
| Eleven remaining native business obligations | Exact settlement tick cases need their own authorized records and real clock receipts. A missing registered rate raises a source error and lacks a typed scoped unavailable-authority disposition. The grouped statement requires certified and pending inputs through the full receipt-driven renderer. The exact healthy replay case requires opening and closing committed posting evidence. Publication assertions require the same revision and correction authority on the actual publication service. |

The previous-period and existing DAG-history regressions retain their independently observed same-lock native evidence. The earlier matched composite also established 22 actual partition revalidations, unchanged authorized source and history data, and no duplicate financial or publication rows. These observations remain separate from the eleven named obligations exercised by the new scope map. [Same-lock native replay](../../reports/v2/ledgerflow-preservation-replay-qualification.json) · [Frozen rubric](../../contracts/v2/ledgerflow/contract.json)

The invariant audit independently authenticated all four retained native ranges and mapped their observations to the 27 frozen LF-G4 instance IDs. The Oracle and repaired replay both conserved 48 manifests and 10,668 raw rows, matched the independently expected signed totals and classification counts for all 22 recoverable partitions, and retained each exact uniquely committed and published digest. The untouched replay attempted two partitions, recorded one rejected validation and committed no financial result. It did not attempt the other 22 partitions or submit a full-world conservation report. Neither benchmark vector is frozen. [Retained invariant audit](../../reports/v2/ledgerflow-retained-composite-invariants.json)

## Archived publication retry

The accepted composite exposes a read-only ordinary publication lookup and writes the first revision inside the actual Airflow `partial_reporting` stage. The staged extension adds an ordinary `POST /publication/<partition>/retry` through the gateway to the existing PostgreSQL publication authority. It reads the exact authorized archived partition and revision in a read-only transaction. Equivalent canonical content returns the stable prior receipt. A different digest for the same revision returns a typed conflict. An absent revision returns `revision_unavailable`. The original candidate retains its accepted lock and reports. [Route and staging](../../environments/v2/ledgerflow/exact_source_controls/revision_routes.py) · [Offline extension preflight](../../reports/v2/ledgerflow-publication-retry-preflight.json)

The extension still needs its own native close followed by both ordinary retry requests with trusted request and response observations and protected archive and financial snapshots. Corrected publication needs a genuine newly authorized and recalculated revision in reconciliation, transactional advancement of its current pointer, and readers and final close assembly that follow that pointer while retaining prior publication bytes.

A complete quarantine extension would need an actual typed classification stage to retain authorized object and row identities, the observed conflicting or invalid reversal facts, and preserved accepted rows through reconciliation. A typed rate result would need existing authority, scope and revision checks to record an explicit unavailable prerequisite without changing the governed commitment path. These interfaces and the case-specific settlement and reporting fixtures remain outside the offline projection findings.

## Reproduction

~~~bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
world="$PWD/.local/v2/m11/worlds-01/ledgerflow-4202"
task="$PWD/.local/v2/standalone-preservation-replay-01/ledgerflow-close-recovery-v2-preservation-replay"
work="$PWD/.local/v2/ledgerflow-exact-source-rerun"
python -B -m qualification.v2.ledgerflow_exact_source_controls \
  --world "$world" --task "$task" --output "$work" --report "$work.json"
~~~
