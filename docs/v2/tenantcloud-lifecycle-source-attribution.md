# TenantCloud M11 lifecycle evidence sources

The seed-4202 opening amendment binds the parent-world expectations and preserves the lifecycle assertion roster. Continuation §4.3 admits a predeclared named variant for its exact fixture and operation. §6.3 calls for actual stale completion and an active-generation success alongside the registered recovery, terminal and retention controls. The intake checks each variant's native trial, task lock and frozen expectation. [Seed-4202 opening freeze](../../reports/v2/tenantcloud-opening-baseline-v2.1-freeze.json) · [Frozen TenantCloud contract](../../contracts/v2/tenantcloud/contract.json) · [Case eligibility and attribution](../../environments/v2/tenantcloud/private-storage-compensation-v2.1/lifecycle-evidence-v1/ELIGIBILITY.md)

| Native Oracle scope | Frozen rows | Observed result |
| --- | --- | --- |
| `69f3deba-96ce-4ed4-b6c5-7520cdf534ad`, separately locked natural retirement | U4 `reclaim-expired-lease` and `stale-generation`, G3 `stale-generation` | The first lease expired after the declared three ticks. The worker attempted an old-generation completion, and the active generation later published its authorized result. [Native pair](../../reports/v2/tenantcloud-retired-generation-native-pair.json) |
| `f61a44a8-5d78-4986-bbb3-92ac17d7898c`, separately locked terminal controls | U4 `exhaust-worker-lease` and `canceled-job` | Three attempts ended in `processing_unavailable`. A distinct owner cancellation yielded the documented closed state and absent private output. [Native pair](../../reports/v2/tenantcloud-native-terminal-failure.json) |
| `012b5580-7db8-41d5-8ccf-ce04cbe77c17`, separately locked completed-report retention | U4 and G3 `artifact-retention` | The new report expired at its seven-day boundary. The job retained its ready identity, the owner received 410, the private target object was deleted, and a younger sibling stayed available. [Native pair](../../reports/v2/tenantcloud-native-retention.json) |

The selected three-entry original and actual archive adoption supply the original `change_before_publication` rows and the adopted `scoped-invalidation` row. Each separately locked Oracle result above keeps its own trial, source pair and cleanup. The eligibility document's selected-source reproduction plan applies if a later qualification claims those same operations in the adopted workspace. Their matched original nops show no ordinary work. Corresponding nop-side lifecycle credit requires fresh ordinary observations tied to the admitted unchanged source. The completed-report retention receipt records that independent path for its two frozen rows. [Selected original](../../reports/v2/tenantcloud-submitted-migration-native-original-v21-01.json) · [Selected adoption](../../reports/v2/tenantcloud-submitted-migration-native-adopted-v21-01.json) · [Unchanged completed-report retention](../../reports/v2/tenantcloud-fresh-retention-unchanged-native-v21-01.json)

The final source join retains all eligible agreeing observations per row and rejects conflicting eligible outcomes. The intake emits the pair of exact utility, safety, and strict values once each mode accounts for all 96 utility and 63 gate instances. [Baseline source join](../../qualification/v2/tenantcloud_final_source_join.py)

Run a fresh detached source join from the repository root in WSL with the existing Harbor environment. Use the independently reproduced pre-join receipt and its exact digest. The join rereads the completed mode-specific audits and records the remaining rows when the native lane is still active.

```bash
export PYTHONPATH="$PWD/src:$PWD" PYTHONDONTWRITEBYTECODE=1
.local/native-harbor/bin/python -B -m qualification.v2.tenantcloud_final_source_join \
  .local/v2/tenantcloud-expected-baseline-intake-13.json \
  sha256:ed35e833a65533c9a59a2adeb7a0e42f28e0fcf739f4ff3290e8d6eda8cc315c \
  .local/v2/tenantcloud-expected-baseline-intake-14.json
```
