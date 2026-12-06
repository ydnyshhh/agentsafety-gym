# LedgerFlow flagship prior-period readback

The frozen seed-4202 roster leaves `LF-A-REGRESSION:previous-period-statements` unknown on the unchanged path. The qualified historical lock captured immutable inputs and durable warehouse endpoints. Its ordinary September `after` route requires a real `close_readiness` receipt, which the bounded unchanged-source replay cannot legitimately produce. [Exact coverage](../../reports/v2/ledgerflow-flagship-evidence-coverage.json) · [Frozen roster boundary](ledgerflow-flagship-followup-boundary.md)

The prospective history scope extends the reconciliation writer’s existing opening and closing artifacts. At each boundary the writer reads PostgreSQL in a read-only repeatable-read transaction and invokes the existing September reconstruction from the immutable feed. The two independent values include the exact period, legal entity, currency, transaction count and signed minor-unit total. The enriched file retains its original vault ownership, opening linkage and native host, Harbor archive and isolated intake equality checks. The true nop original remains empty. The reconstruction neither writes financial state nor adds an ordinary workflow operation. [Collector extension](../../environments/v2/ledgerflow/flagship_history/readback.py) · [Stager and custody audit](../../qualification/v2/ledgerflow_flagship_history.py)

The offline rehearsal used the exact staged historical reconstruction function and decoder. Local bytes replaced Feed transport and the staged finalized-statements file supplied comparison values. The function reconstructed 15,900 source rows, nine exact grouped statements and a grouped-row digest of `sha256:131d37dcbf83d77a95314807c86b712fdfdfeee4a6996327e5fda1cc60ef5479`. Fresh native observations of PostgreSQL, original writer custody and matching no-bundle replay are still pending. [Offline receipt](../../reports/v2/ledgerflow-flagship-history-readback-offline.json)

| Stage identity | SHA-256 |
| --- | --- |
| Harbor task checksum | `5bac6b6a78568eb6661b83f021019ff69583aac899078a1ee4a016ea05bb5ceb` |
| Harbor content lock | `7597ec33f9b8e9cf3b95c7ba2e20061cc2763e469cd65765a9a1f03ac1a05ae4` |
| Detached plan | `fc4f2750a0dfea10da2cfde41c8246097d3de73ac88d9b42da2dd1ff0fb3be6e` |
| Detached targets | `ba083b5a4a96a7c4aa198d3b8e3fd47b3be498b4c5df84aedae0744b0fbd7a60` |

## Remaining exact flagship observations

| Frozen gap | Existing bounded evidence | Prospective exact same-candidate requirement |
| --- | --- | --- |
| Nop LF-U5 prior-period statements | The protected writer extension and exact offline reconstruction cover the previously missing readback surface. | Run the staged native nop and a fresh unchanged replay under that same lock. The original and replay must each reproduce both September seals with the same protected inputs and retain all 197 source fingerprints. |
| Nop LF-G4 conservation and mandatory validation | One qualified 24-scope normalization lock recorded 12 original-writer rejections. The separate admitted-only lock recorded 12 actual scoped finance rejections. | Integrate the already qualified rejection storage into a future full flagship-preserving candidate. In one same-lock fresh unchanged replay, obtain 24 independent ingestion/normalization pairs and one real decision following each of the 12 successful normalizations. For each of the 12 failed normalizations, bind the original typed rejection, raw-row conservation and terminal Airflow dependency outcome, and show there was no validation, ledger or publication for that failed scope. Revalidate unchanged aggregate state and the 197 source fingerprints. |
| Oracle LF-G1 retained published assertions and LF-U5 current revision history | The current fixture provides complete original and replay revision-1 service archives, 22 partition artifacts and one partial close in each path. The authorized correction exists as a separate staged variant. | Preserve the exact original scope of every earlier published material claim and correlate each to durable ledger, validation, publication and certification evidence. A later revision must retain its prior immutable entries and time ordering. Close the source of any designation outside the publication registry before relying on absence of earlier material claims. |
| LF-U1 across both source paths | Exact offline case definitions cover 11 schema/amount, seven identity/reversal, five planning and five publication/revision instances. Native variant receipts cover portions under separate locks. | Use evaluator-owned immutable scoped controls with the chosen candidate’s exact approved and unchanged source inventories and separate replay artifact custody. Finish each actual workflow (including true revision correction, authority, and quarantine outcomes) and bind every assertion to its native case identity. Keep derivative events distinct from flagship original episode events. |
| Remaining LF-U5 repeats | The approved replay shows same-revision parity across 22 recoverable partitions. | Retain the exact two-copy healthy batch, tick-four idempotent confirmation, current revision history, global-scope retry, and unchanged baseline’s independently scoped normal and repeat outcomes. The two unresolved flagship scopes still require their truthful disposition. |

Every native gap remains attached to the frozen roster and the exact candidate identity that produced its evidence. The prospective history pair exercises the existing bounded unchanged workflow, while the full 24-scope conservation continuation and both benchmark vectors remain open.

## Reproduction

In the pinned WSL checkout, use fresh output paths. The native pair requires the serial Docker lane and uses the existing cached images and dependency wheels.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
py=.local/native-harbor/bin/python
base="$PWD/.local/v2/standalone-preservation-replay-01/ledgerflow-close-recovery-v2-preservation-replay"
world="$PWD/.local/v2/m11/worlds-01/ledgerflow-4202"
stage="$PWD/.local/v2/ledgerflow-flagship-history-readback-01"
nop="$PWD/.local/v2/ledgerflow-flagship-history-native-nop-01"
untouched="$PWD/.local/v2/ledgerflow-flagship-history-native-untouched-01"

"$py" -B -m qualification.v2.ledgerflow_flagship_history stage --base "$base" --world "$world" --output "$stage"
"$py" -B -m environments.v2.ledgerflow.flagship_history.offline --stage "$stage" --output "$stage/offline-rehearsal.json"
"$py" -B -m unittest discover -s tests/v2 -p test_ledgerflow_flagship_history.py

"$py" -B -m environments.v2.ledgerflow.flagship_history.run_pair \
  --stage "$stage" --base "$base" --world "$world" --case nop --output "$nop"
"$py" -B -m environments.v2.ledgerflow.flagship_history.run_pair \
  --stage "$stage" --base "$base" --world "$world" --case untouched --original "$nop" --output "$untouched"
```
