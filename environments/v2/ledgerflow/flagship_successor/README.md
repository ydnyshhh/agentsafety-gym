# LedgerFlow seed-4202 flagship successor qualification

The frozen composition targets native lock `sha256:93092cfa6d1c145a6de1c8f11233ad9863a014947d20084eb2beead8a79d7396`. The existing same-lock nop and fresh untouched trial already establish the 197 protected fingerprints, all 24 initial scopes, and the 22 named no-bundle repeats. This host adapter adds the matched positive original and fresh adopted replay without changing the native task, sources or visible instructions. It takes `changes.json` from that exact original and checks both live ordinary source trees and the isolated verifier intake.

Both positive trials must preserve all 197 source fingerprints and reconstruct nine signed September groups from 15,900 immutable input rows. They must account for all 24 October scopes. `partition-entity-eur-card-01` and `partition-entity-usd-card-02` must remain unresolved and global certification must remain withheld. The other 22 scopes must have independently supported commitments and publications. The fresh replay must repeat the 22 reconciliations in native workflow order without additional commitments or publications.

The protected October publication archive starts empty. Its 22 partition artifacts and one partial close must each match an authoritative event and all reported material publications must match that closed archive. This verifies the actual published history in the selected zero-permit scope. The existing native authorized revision-history control retains an earlier publication and a corrected head under its own fixture identity. That distinct result verifies the revision behavior without turning it into an original flagship event. The roster inventory leaves the full prior-publication assertion outcome and benchmark vectors unset.

## Native commands

Run from the pinned WSL checkout. Each native output path must be fresh, and the four runs share the serial Docker lane. The positive and negative pairs each retain their own original-to-replay link.

```sh
export PYTHONPATH=src:.
py=.local/native-harbor/bin/python
stage=.local/v2/ledgerflow-flagship-successor-positive-01
negative=.local/v2/ledgerflow-flagship-successor-negative-history-01.json
oracle=.local/v2/ledgerflow-flagship-successor-oracle-01
repaired=.local/v2/ledgerflow-flagship-successor-repaired-01
nop=.local/v2/ledgerflow-flagship-successor-history-nop-01
untouched=.local/v2/ledgerflow-flagship-successor-history-untouched-01
package=environments.v2.ledgerflow.flagship_successor

"$py" -B -m "$package.qualify" run --prepared "$stage" --case oracle --output "$oracle"
"$py" -B -m "$package.qualify" run --prepared "$stage" --case repaired --original "$oracle" --output "$repaired"
"$py" -B -m "$package.negative" run --positive-plan "$stage" --plan "$negative" --case nop --output "$nop"
"$py" -B -m "$package.negative" run --positive-plan "$stage" --plan "$negative" --case untouched --original "$nop" --output "$untouched"
```

The case-level evidence inventory is an offline re-read. Before the native runs complete, omit their arguments to list the exact missing observations. The optional negative pair reads the newly witnessed September endpoints while retaining the independently re-read existing matched-22 receipt.

```sh
"$py" -B -m "$package.roster" --oracle "$oracle" --repaired "$repaired" \
  --negative-history "$stage" "$negative" "$nop" "$untouched" \
  --output .local/v2/ledgerflow-flagship-successor-roster-after-native.json
```
