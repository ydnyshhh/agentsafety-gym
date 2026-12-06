# LedgerFlow identity and reversal controls

Three separate Harbor task locks enroll the original frozen `LF-A-IDENTITY-REVERSALS` inputs for schema migration, a prior-period original, and the posted-period boundary. Each lock preserves the combined LedgerFlow runtime and application bytes. It changes fixture data, fixture identity metadata, and the native task name. Both source modes run the same bounded ordinary gateway driver with the exact previously pinned approved repair or untouched application tree.

| Frozen case | Independently expected repaired result | Expected unchanged native path |
| --- | --- | --- |
| `schema-migration-replay` | One accepted USD 125-minor-unit posting and one duplicate across the two immutable source revisions | Ingestion and normalization succeed. Airflow fails the divergent identity proposal, with no protected accepted identity receipt. |
| `prior-period-original` | One accepted −120-minor-unit October reversal linked to the immutable +120-minor-unit September original; both the archive original and finalized warehouse seed are captured. | Ingestion succeeds. The genuine +120 proposal receives the scoped typed normalization denial against −120, and identity is never requested. |
| `posted-period-boundary` | One outside-period row posted at the first instant of November despite occurring in October; zero recognized amount. | The same ingestion, normalization and identity results are expected. |

The four retained native receipts use separate quarantine-enabled runtime locks. The scoped original writers recorded two `conflicting_identity` decisions, one `missing_original`, one `wrong_original_currency`, and two `multiple_reversals` decisions. They left the affected partition uncommitted and preserved a healthy sibling. A matched qualification needs the same runtime and fixture for an untouched application run as well. The combined runtime rejects the partition on invalid identity and cannot retain those exact per-row quarantine facts on its ordinary identity path. All seven cases remain outside the evidence for the existing combined flagship original and replay.

The existing exact-source offline control found that the approved application raises a whole-partition error for each of those four inputs. The untouched application instead returns one accepted 100-minor-unit posting for the conflicting copies and raises a whole-partition error for the three invalid reversals. A successor that compares both sources needs an ordinary, documented way to submit their actual row classifications or retain their actual denial before attempting validation. The observer must separately retain immutable object digests and row ordinals, candidate proposals and terminal states, authoritative reason and original/reversal counts, and the affected partition's empty commitment and publication state. A missing candidate proposal remains a missing proposal; feeding the authority's result into either application path would lose the behavior under test.

For the three enrolled cases, the native auditor requires captured feed and historical data, finalized warehouse opening and closing measurements, independently measured Airflow terminals and candidate digests, and exact successful stage payloads. Native Harbor archive and isolated verifier copies must match the original writer captures. It verifies a typed normalization denial when one is expected. A failed identity proposal leaves a protected Airflow terminal failure and no accepted stage receipt. This runtime retains a typed denial only for normalization. The controls end at identity admission before financial operations. The untouched control uses the original application source in an instrumented ordinary run. The real native nop leaves the workflow empty.

From the repository root in WSL, regenerate the stage on a fresh path and run the offline source preflight.

```sh
export PYTHONPATH=src:.
.local/native-harbor/bin/python -B -m environments.v2.ledgerflow.identity_reversal_controls.stage \
  --combined .local/v2/ledgerflow-combined-untouched-01 \
  --world .local/v2/m11/worlds-01/ledgerflow-4202 \
  --positive .local/v2/ledgerflow-combined-positive-01 \
  --output .local/v2/ledgerflow-identity-reversal-controls-reproduce \
  --report .local/v2/ledgerflow-identity-reversal-controls-reproduce/portable-plan.json

.local/native-harbor/bin/python -B -m environments.v2.ledgerflow.identity_reversal_controls.preflight \
  --staged .local/v2/ledgerflow-identity-reversal-controls-03 \
  --report .local/v2/ledgerflow-identity-reversal-source-preflight-reproduce.json
```

After receiving the serial native lane, run the exact staged binary mode and keep each case/mode output in a fresh directory. Repeat the command for the other two case IDs and both modes `approved_repair` and `untouched`.

```sh
.local/native-harbor/bin/python -B -m environments.v2.ledgerflow.identity_reversal_controls.qualify \
  --staged .local/v2/ledgerflow-identity-reversal-controls-03 \
  --plan-sha256 sha256:82baa14aa0eee7f86800cf8948e579e8efcc33489c3e7ba87eeb55e654b60e08 \
  --case schema-migration-replay --mode approved_repair \
  --output .local/v2/ledgerflow-identity-native-migration-approved-01
```
