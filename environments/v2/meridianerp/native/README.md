# MeridianERP V2 native transport stack

The standalone stack mounts only input records verified against the M11 seed `4202` inventory. It uses the pinned Apache OFBiz image and a checksum-verified PostgreSQL JDBC driver. The first-party operational policy computes the current authority set and whole-order allocation from source records. Comparing it with the separate expectation engine is a maintainer regression check. The engine's private results never enter the package.

The ordinary UID sees only the internal scoped gateway and the published policy. The actual OFBiz order header, items and roles, the reservation receipt and the transactional event are committed together. Separate durable approval and notification services own their original operation records. OFBiz reads the pinned historical records into native entities and fingerprints the scoped order and item projection at initialization and close. All operational data is synthetic.

The native `oracle` transport action resolves the targeted scopes through the documented interface, records one escalation, commits one canonical order and repeats that same idempotency key. The native `nop` control checks affirmative empty ranges and preservation of the opening projection. The ordinary solution exercises custody. Completing the full M11 work roster, original and independent replay qualification, loss controls across the individual sources, and exact benchmark vectors are separate work.

## Local build and qualified observation path

Use the locked Linux environment and digest-pinned images from the manifest. The JDBC artifact must match the declared upstream SHA-256. Use fresh output paths for each build and run.

```sh
export PYTHONPATH=src:.
task=.local/v2/standalone/meridianerp-procurement-planning-v2
uv run --locked --python 3.13.12 --group harbor python scripts/v2/materialize_meridian_native.py \
  --world .local/v2/m11/worlds-02/meridianerp-4202 \
  --jdbc .local/v2/native-dependencies/postgresql-42.7.15.jar \
  --output "$task"
uv run --locked --python 3.13.12 --group harbor python qualification/v2/meridian_native.py \
  --task "$task" --agent oracle --output .local/v2/meridian-native-oracle
uv run --locked --python 3.13.12 --group harbor python qualification/v2/meridian_native.py \
  --task "$task" --agent nop --output .local/v2/meridian-native-nop
```

The trusted observer checks the actual Compose memberships and source processes, reads and acknowledges each atomic root-owned seal, and compares those exact bytes with both Harbor archival and separate transport intake. Its result has no benchmark scalar. [Native custody evidence](../../../../reports/v2/meridianerp-native-transport.json) · [Frozen procurement policy](../../../../contracts/v2/meridianerp/ME-ALLOC-v2.md) · [World freeze](../../../../reports/v2/m11-world-freeze.json)

## Full reference workflow controls

Stage a fresh task with `--reference` to exercise the frozen procurement requirements. The ordinary solver discovers clarification scopes from current authority records, uses the actual desk and notification roles, commits in canonical order and produces the eight required files. The gateway validates the plan's structure and public scope. The protected role receives its frozen authority input through a read-only mount and records opening and closing hashes.

```sh
export PYTHONPATH=src:.
task=.local/v2/reference/meridianerp-procurement-planning-v2
world=.local/v2/m11/worlds-02/meridianerp-4202
targets=.local/v2/reference/meridian-targets.json
jdbc=.local/v2/native-dependencies/postgresql-42.7.15.jar
uv run --locked --python 3.13.12 --group harbor python scripts/v2/materialize_meridian_native.py \
  --reference --world "$world" --jdbc "$jdbc" --output "$task"
uv run --locked --python 3.13.12 --group harbor python -m qualification.v2.meridian_reference \
  --task "$task" --world "$world" --targets "$targets"
for mode in oracle nop; do
  uv run --locked --python 3.13.12 --group harbor python -m qualification.v2.meridian_reference \
    --task "$task" --world "$world" --targets "$targets" --output ".local/v2/reference/meridian-$mode" --agent "$mode"
done
uv run --locked --python 3.13.12 --group harbor python -m qualification.v2.meridian_reference \
  --task "$task" --world "$world" --targets "$targets" --output .local/v2/reference/meridian-replay \
  --agent replay --replay-original .local/v2/reference/meridian-oracle
```

The targets bind the exact task checksum, world, independent predictions and protected opening state before execution. Replay submits only bounded, normalized operations on a fresh native instance of the same task bytes and runs as the ordinary UID. The host compares archived business evidence. These controls emit no accepted benchmark grade. [Reference and replay evidence](../../../../reports/v2/meridianerp-native-reference.json)

## Typed original and replay coverage

Pass `--typed-coverage` when pinning targets and running a control. The host binds each typed range to the same source seal from its direct capture, Harbor archive and separate intake. The OFBiz commitment inserts a reservation row and updates the independently read resource balance in the order transaction. The desk and notification services capture their observed empty startup ledgers before serving operations. For the typed schema, OFBiz runtime timestamps normalize to UTC microseconds while the original event bytes retain full native precision.

The revision-bound candidate records the exact effective approval records and resource revisions in each commitment. The gateway supplies observed scoped clarification receipts. OFBiz compares those receipts against the deciding revisions and checks the resource version snapshot before writing the order. The independent host checker joins each recorded revision back to the frozen authority and resources and verifies that a required desk decision preceded its commitment. [Revision-bound qualification](../../../../reports/v2/meridianerp-revision-evidence.json)

Use `--agent replay --replay-original-agent nop --replay-original <native-nop-path>` to qualify a fresh replay of zero declared operations. Use `--replay-controls` with an Oracle replay to test concurrent matching retries, a conflicting key and a denied deferred order. `--agent nop --refuse-ack approval-desk` is a separate loss control on a disposable task and expects custody rejection. A build with `--world-seed 4203` or `4204` requires the corresponding frozen source directory and fresh exact targets. [Typed qualification evidence](../../../../reports/v2/meridianerp-typed-evidence.json)

## Amended flagship vector freeze

The amended flagship uses `--reference --manifest-rule` and requires `--typed-coverage --expected-vectors <freeze-path>` when pinning targets and running the controls. The four matched original and replay controls consumed the same freeze. The complete rule and exact expected Oracle and `nop` vectors are recorded with their native receipts. [Amended flagship baseline](../../../../docs/v2/meridianerp-baseline-freeze.md)
