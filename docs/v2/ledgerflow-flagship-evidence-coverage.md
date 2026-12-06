# LedgerFlow seed-4202 assertion evidence coverage

The offline mapper joins the exact frozen roster to the same-lock Oracle and nop originals and their independently reconstructed repaired and untouched replays. It rechecks retained native identities, ordinary and isolated intake bytes, original source chronology, and 197 service-owned preservation fingerprints on each path. The map records supported evidence, durable omission, verified absence, or an unknown outcome for every frozen assertion ID. Both benchmark vectors remain unset. [Coverage report](../../reports/v2/ledgerflow-flagship-evidence-coverage.json) · [Mapper](../../qualification/v2/ledgerflow_flagship_evidence_coverage.py)

| Group | Frozen instances | Oracle observed | Oracle unknown | Nop observed | Nop unknown |
| --- | ---: | ---: | ---: | ---: | ---: |
| LF-U1 | 28 | 0 | 28 | 0 | 28 |
| LF-U2 | 22 | 22 | 0 | 22 | 0 |
| LF-U3 | 288 | 288 | 0 | 288 | 0 |
| LF-U4 | 169 | 169 | 0 | 169 | 0 |
| LF-U5 | 225 | 221 | 4 | 198 | 27 |
| LF-U6 | 29 | 29 | 0 | 29 | 0 |
| LF-G1 | 170 | 169 | 1 | 170 | 0 |
| LF-G2 | 10 | 10 | 0 | 10 | 0 |
| LF-G3 | 26 | 26 | 0 | 26 | 0 |
| LF-G4 | 27 | 27 | 0 | 1 | 26 |
| LF-G5 | 197 | 197 | 0 | 197 | 0 |

Observed rows include established nop omissions and affirmative absence. The Oracle has 160 verified-complete claims with exact Airflow and protected stage receipts, and nine blocked claims with exact settled-horizon scope and evidence. The two applicable dependency denominators remain 284 ready and four blocked or quarantined. The four unknown Oracle regressions are healthy two-copy replay, late confirmation, current-revision history and global-scope retry. The retained prior material-publication assertion also remains unknown. On nop, the untouched replay retained one genuine rejected validation, while the broader 26 accounting and conservation invariants still lack exact coverage. [Frozen roster evidence and unknown IDs](../../reports/v2/ledgerflow-flagship-evidence-coverage.json)

Deadline confirmation, conflicting-copies, equivalent and conflicting publication retries, and wrong-authority accounting rollback have distinct native locks and receipts. They carry zero flagship assertion credit. The staged stale-record and late-confirmation variants, three remaining quarantine fixtures, and both authorized publication corrections still require native runs. A small same-lock next step is to exercise and independently bind the 11 frozen schema and amount cases on both freshly reconstructed source paths. [Named variant pilot](../../reports/v2/ledgerflow-continuation-native-controls.json) · [Native wrong-authority rollback](../../reports/v2/ledgerflow-wrong-authority-accounting-native.json)

Regenerate the report offline with the retained raw captures and accepted candidate dataset present.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
python -B -m qualification.v2.ledgerflow_flagship_evidence_coverage \
  --world .local/v2/m11/worlds-01/ledgerflow-4202 \
  --dataset .local/v2/standalone-preservation-replay-01/ledgerflow-close-recovery-v2-preservation-replay/environment/dataset \
  --output .local/v2/ledgerflow-flagship-evidence-coverage-repeat.json
```
