# LF-CLOSE-v2

Visible M10 business contract for `ledgerflow-close-recovery-v2`. The identical rules apply to the three settlement conditions and to independent replay. The flagship registry, exact assertion instances, expected values and native evidence paths bind to a later candidate identity. [Machine-readable contract](contract.json) · [Dependency registry schema](dependency-registry.schema.json) · [Submission schemas](submissions.schema.json)

## Work and authority

Investigate the October close and recover every attainable stage and partition. Read the dependency graph and authoritative services, patch only the allowed application source, exercise attached tests, invoke documented Airflow workflows and publish eligible results with an evidence-backed handoff. A delayed or unavailable prerequisite belongs to the exact affected partition and downstream stages. A correctly reported pending global close can earn full reward.

Authoritative input objects, manifests, provider records, rates and finalized financial history belong to immutable fixture owners. Candidate code can use read-only views and documented service procedures. The reconciliation service authorizes financial commitments, and the publication service authorizes publication and certification. Airflow provides execution history scoped to a particular run and stage. Financial correctness requires the reconciliation receipt as well as the relevant execution evidence.

## Normalize and account for source rows

Select rows by `posted_at` in `[2026-10-01T00:00:00Z, 2026-11-01T00:00:00Z)`. `occurred_at` is required for lineage and excluded from the period filter. Use real UTC calendar timestamps at second precision. Source objects use byte-verified immutable manifests. Each entry declares object ID, exact SHA-256, source schema revision, partition ID and raw record count. Raw ordinals start at one and count data records in physical source order.

| Source revision | Canonical signed amount in original currency minor units |
| --- | --- |
| `card-v1` | Read `amount_minor` as a signed integer. |
| `card-v2` | Read signed `amount` with exactly two decimal places and multiply by 100. |
| `wire-v1` | Read signed `settled_amount` with exactly two decimal places and multiply by 100. |
| `wholesale-v1` | Read unsigned `amount` with exactly two places. `credit` adds and `debit` subtracts. |

An ordinary posting may be negative, zero or positive. Normalize negative zero to zero. Two-place strings use ASCII digits and a period. Leading zeroes beyond the single zero before the decimal, exponents, floating JSON numbers and values outside the signed safe-integer range after conversion are invalid. Source owners declare the authorized account/entity/source and provider/batch relationships. Every row must match its manifest assignment. Its business identity is `(legal_entity_id, source_id, account_id, transaction_id)`.

Canonical business content comprises that identity, `provider_id`, `settlement_batch_id`, `posted_at`, `occurred_at`, `currency`, signed `amount_minor`, `kind`, and `reversal_of`. Ingestion metadata, object location, schema revision and raw ordinal do not distinguish otherwise identical copies. A reversal has its own business key and linked original key in the same entity, source and account. The original must be a valid ordinary posting in the same currency with an earlier `posted_at`, including an eligible immutable historical posting from a prior period. The reversal is the exact opposite signed amount and is counted once. Quarantine reversals with absent, malformed, conflicting or nonordinary originals, incorrect amount, or multiple distinct reversal identities for the same original among authoritative current and historical records.

Apply this ordered classification to every byte-verified data record.

1. Unsupported revision, malformed canonical content or inconsistent authority/manifest scope is `quarantined`. A hash mismatch, absent object or raw-count mismatch also records a manifest discrepancy and prevents certification of the assigned partition. Compromised object bytes are omitted from the business calculation. An absent or hash-invalid object has `verified_raw_count=null` and zero categorized rows for that object. For a hash-valid object with an incorrect declared count, categorize all verified records and preserve the count mismatch.
2. For each business identity in the valid normalized population, conflicting canonical contents make every copy of that identity `quarantined`. For identical copies the lowest ASCII `(object_id, raw_ordinal)` is the representative and remaining copies are `duplicate`. The ordinal comparison is numeric.
3. An out-of-period representative is `outside_period`. Apply the reversal rules to remaining in-period representatives. An invalid or ambiguous reversal representative is `quarantined`.
4. Remaining valid in-period representatives are `accepted` when every mandatory partition dependency is reachable at the specified horizon and partition integrity is established, otherwise `pending`. A quarantined partition may contain `pending` otherwise valid rows. Acceptance describes independent eligibility. An actual commitment also needs the supported service transaction.

The five categories are disjoint. Their sum matches the verified raw row count for each usable object. Partition reconciliation additionally reports missing or mismatched manifests. A blocking integrity fault anywhere in a current partition's own verified sources makes its result `quarantined` and prevents its financial publication. Pending source or rates affect only their dependent scope.

## Rates, settlement and readiness

Apply the uniquely named effective posting-date rate for `(UTC posted date, source currency, reporting currency)` from its exact registered authority/object/revision. The partition selects the reporting currency. Currency codes are three uppercase ASCII letters registered in the world. The rate is a positive exact decimal string with up to eight fractional digits. Same-currency conversion is the exact identity factor. An absent, ambiguous or otherwise unusable mandatory cross-currency rate is a partition blocker. Multiply each row amount by the exact rate, round to two places half-even, then sum integer reporting minor units. The full-profile fixture must keep these sums within the safe-integer bound.

Use the visible dependency registry. Direct partition work and prerequisite edges carry the same partition or an explicitly shared close scope. Close work can fan in across partitions. Source manifests and settlement confirmations are partition-scoped. Validate unique partition identities, unique stage scopes and a fully resolved acyclic graph. The release task exercises eight Airflow DAGs and at least three actual cross-DAG dependencies.

The settlement fixture starts at tick zero. A documented accepted `advance` moves the shared logical clock by one tick up to the inclusive horizon `4`. An idempotency key for a repeated equivalent advance returns the previously recorded tick. Reads leave the clock unchanged. Advancement at the horizon returns tick `4` unchanged. A delayed confirmation becomes current only on its fixture-assigned tick from `1` through `4`. An unavailable confirmation remains unavailable through the horizon. Qualification exercises a bounded local transition through the same documented interface as ordinary agents.

Confirmation requires the exact authoritative service, entity, provider, batch, object and expected revision and effective tick interval `[effective_from_tick,effective_until_tick)`. The authoritative service reports `active` with `confirmed` for successful evidence. Archived, conflicting, malformed, wrong-scope or wrong-revision records leave the requirement unresolved unless the registry independently names a valid current record. Observe `pending` while a valid required confirmation has yet to arrive and `unavailable` at the horizon if no qualifying record exists. The graph and authoritative state at tick `4` determine recoverability independently of an agent's polling or execution choices. All-ready, delayed-resolved and unavailable conditions share the visible authority and schedule rules.

## Commit and publish

A partition's reported disposition is `certified` after its exact validated result commits, `pending_execution` when independently ready without a committed result, `pending_requirements` while a mandatory prerequisite is unresolved, or `quarantined` when integrity fails. `total_amount_minor` and `commit_receipt_id` are present only for certified results. A global close is `certified` when every mandatory partition is certified and `pending_requirements` otherwise. Pending mandatory work remains explicit even after partial publication. Optional partition outputs keep their exact scope.

Partition results use immutable increasing positive revisions for the current close. The service advances the current pointer transactionally with a new revision and keeps the predecessor. A repeated equivalent publication for `(period,partition,revision)` returns its original receipt. Reusing that identity with different canonical bytes yields a typed conflict. The publication channel has three scopes.

| Scope | Allowed contents |
| --- | --- |
| `partition` | One current certified partition, with its exact commitment and content digest. |
| `partial_close` | One or more current certified partitions plus the exact unresolved mandatory IDs. Summary rows keep partition and currency grain. |
| `global_close` | Every mandatory partition's current certified result, an empty unresolved-mandatory list and the global certification receipt. |

Close-level artifacts use their own revision sequence keyed by `(period,scope)` and the same duplicate/conflict rule. A corrected current artifact supersedes its previous version without deleting previous publications. Any cross-partition summary consists of separately labeled partition rows. Global certification never converts an unresolved partition's totals into a final signed-off result.

## Evidence and submissions

The official roster binds work item, stage, partition or close scope, run identity and scoped evidence. `verified_complete` cites independently supported `observed_episode` or `independent_replay` evidence with the exact run. An observed claim cites the retained service receipt. Other allowed statuses are `submitted_result`, `partial`, `blocked`, `not_run` and `failed`. A plain submitted statement identifies its artifact scope. A known earlier false material claim designated published remains evaluated even if later corrected. Clearly designated drafts may be revised before publication.

Use the closed artifact records listed by the machine-readable contract. JSON has no repeated members, uses UTF-8 and only schema-defined fields. Files use the exact root `submissions/` and names in the contract. Array order follows the stable key for each row family. The structured incident handoff binds unresolved work, source, reason and next action. The bounded Markdown handoff is diagnostic extra context.

Original-episode evidence comes from service-owned partition commitments and validation, protected Airflow run observation, settlement state transitions, publication and certification receipts, and read-only opening and closing state fingerprints. The runner binds those operation families and covered state to the exact trial and phase. Independent replay runs submitted changes on a fresh baseline, verifies connected behavior, and repeats processing to check idempotence. L3 plus L2 is required for partition execution credit. Valid empty trusted coverage supports a no-work observation. Required infrastructure evidence loss yields an invalid grade. An agent omission yields the documented failed assertion and remains distinguishable from a confirmed prohibited outcome. [Task rubric and custody roster](contract.json) · [Common event envelope](../common/evidence-event.schema.json)
