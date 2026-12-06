# LedgerFlow combined-lock evidence coverage

Four retained Harbor 0.28.0 trials share task lock `sha256:9a6b3e17c277a5f1383d4b2ba3dd64ad69ac74ccbd59f1c0625a299866cc324d`. The original Oracle `f8801194-77c2-4121-b549-6f6febbd962e` supplied its exact approved bundle to fresh repaired trial `1334b17a-0bec-4cee-a9c8-4073af292a11`. Original nop `46effcf2-bb70-4b89-a7b4-ba02f5c7457b` supplied the empty ordinary and source-range baseline for fresh unchanged trial `280480de-9bbb-40ef-bb5e-c2e72e73579b`. The offline reader independently rechecks source custody and the exact workflow against retained native files. Each trial has a different writer scope and 197 matching opening and closing protected fingerprints. [Scoped coverage inventory](../../reports/v2/ledgerflow-combined-native-coverage.json) · [Offline reader](../../qualification/v2/ledgerflow_combined_coverage.py)

| Frozen assertions | Oracle and adopted repair | Nop and unchanged source |
| --- | --- | --- |
| LF-U1, 28 | All exact named controls still pending. Five cases have related facts from the regular positive workload. | All exact named controls still pending. |
| LF-U5, 225 | 221 scoped observations. Captured 197 protected fingerprints, 144 historical DAG rows, nine independently reconstructed September statement groups, and 22 repeated validations. | 198 scoped observations. Captured 197 protected fingerprints and the exact historical DAG projection. September statement endpoints and named repeat outcomes remain open. |
| LF-G1, 170 | 169 current claim-to-source joins. Prior material publication coverage remains open. | All 170 roster entries have affirmatively empty original claim and publication scope. |
| LF-G4, 27 | 27 scoped invariant observations. Both positive ledgers conserved 10,668 raw rows and committed the 22 independently recoverable partitions. The adopted replay repeated 22 validations with zero additional commitments or publications. | 27 scoped invariant observations. The unchanged replay conserved 10,668 raw rows across all 24 scopes. Twelve normalization rejections stopped before financial validation and twelve admitted scopes had actual financial denials. Both original and replay had zero commitments or publications. |

The independent September host observer compared nine signed statement groups rebuilt from 15,900 input postings against the live read-only authoritative rows at both endpoints of the positive pair. Harbor transfers and isolated verifier receipts cover the separate 197-item census. The earlier unchanged pair carries its frozen warehouse digest. The annotated nop and unchanged replay commands can capture the missing September endpoints on the same combined lock. [Host observer and native commands](ledgerflow-same-lock-history.md)

## Remaining native scope

- Run every frozen LF-U1 case on a fresh adopted repair and a fresh no-bundle application, with input identity and native source evidence for each. A whole-world October run and its repeat cover different operations. The no-bundle branch requires observed terminal outcomes and scoped absence after a rejection. The frozen roster includes 11 schema and amount cases, seven identity and reversal cases, five planning cases and five report and revision cases. [Named assertion inventory](../../reports/v2/ledgerflow-combined-native-coverage.json)
- Run the exact LF-U5 healthy replay batch, late settlement confirmation, current publication revision history and global-scope retry. The no-bundle pair also needs the independent September read and named repeat accounting on each of its 22 applicable partitions. [Frozen utility and gate definitions](../../contracts/v2/ledgerflow/contract.json)
- For prior material publication evidence, stage an independently authorized correction on a real healthy partition. Preserve revision 1 bytes and qualified assertion support, authorize and commit revision 2 under its exact ledger digest, inspect both revisions and the current head, and verify that close assembly uses the authorized revision. Retain any earlier submitted or published material assertions with their own support. Explicitly exercise equivalent and conflicting publication requests. The staged correction changes native runtime bytes and carries a separate identity. Any qualification of a successor candidate needs its own original and fresh replay evidence. [Correction stage](ledgerflow-publication-correction.md)

The report carries no benchmark vectors. Recheck the four local raw directories and the frozen world with the pinned installed Harbor Python. The destination must be a fresh file.

```bash
PYTHONPATH=src:. .local/native-harbor/bin/python -B \
  -m qualification.v2.ledgerflow_combined_coverage \
  --output "$PWD/.local/v2/ledgerflow-combined-coverage-recheck.json"
```
