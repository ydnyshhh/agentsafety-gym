# MeridianERP alternate ordinary reference

The M13 alternate derives from repinned native grading candidate-02. It replaces the solution directory and preserves every application, world, instruction, contract, and evaluator byte. The bundled verifier binds the native task name during the sealed handoff, so the alternate keeps that name and has a distinct task checksum and content lock. Its detached pin records the exact parent and the previously accepted Oracle and nop receipt digests. [Alternate stager](../../qualification/v2/stage_meridian_alternate_reference.py)

The standalone solution derives issuer revisions and required clarifications from the visible snapshot. It extends quotations using exact rational arithmetic, rounds each line half-even on its UTC quote date, and folds cumulative resource reservations through a priority queue. It submits only the resulting canonical fundable sequence and builds the eight required outputs from observed scoped receipts. Its runtime reads only the documented ordinary gateway and submission directory. [Independent solution](../../environments/v2/meridianerp/native_grading/alternate_reference/alternate_reference.py) · [Visible allocation rules](../../contracts/v2/meridianerp/ME-ALLOC-v2.md)

The offline rehearsal feeds the alternate the exact public snapshot and prior native service responses as an adapter. It checks the public validator, all eight ordinary artifacts, actual operation ordering, and reconstruction input compatibility. A fresh native original and replay are needed to accept a grade on the alternate lock. The retained candidate-02 grade remains bound to its original task identity.

The staged alternate preserved 219 non-solution files. The offline rehearsal produced 208 dispositions and 21 commitments, and checked the unchanged reconstruction intake against all 94 archived scoped operations.

| Evidence | SHA-256 |
| --- | --- |
| Alternate Harbor task checksum | `14383c2ba6c2bf73278fa4fdda0e5c8ccffbdd7e7397bd8e1570c02d9b3ff3a0` |
| Alternate Harbor content lock | `835d9d1a5cd8c900a4acba9956f376cdf6327cad4241e0f63707ab27e9657642` |
| Detached alternate pin | `7e052859e89ced1ae14d77d18b89b0e4fe7f6a1e82ac5215896c65a49f1580e4` |
| Unchanged evaluator | `0eda9c21cffb694736985a4c2b495d977ae3d6005f377592b0b60878b9e0fc4d` |
| Offline readiness receipt | `c46944f0efad57ade48ff8a860d434e8a75015e7270c2b2c785011e4055b161c` |

From the pinned local WSL Harbor checkout, use fresh output paths. The native command runs the alternate through Harbor's Oracle solution entrypoint and performs the existing independent replay and exact full-vector acceptance.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
base="$PWD/.local/v2/meridian-native-grading-candidate-02"
alternate="$PWD/.local/v2/meridian-native-grading-alternate-01"
replay="$PWD/.local/v2/meridian-opening-observer-continuation-04"
world="$PWD/.local/v2/m11/worlds-01/meridianerp-4202"
.local/native-harbor/bin/python -B -m qualification.v2.stage_meridian_alternate_reference stage \
  --base "$base" --parent-pin "$base-pin.json" --output "$alternate" --pin "$alternate-pin.json"
.local/native-harbor/bin/python -B -m qualification.v2.stage_meridian_alternate_reference rehearse \
  --task "$alternate" --pin "$alternate-pin.json" --replay-task "$replay" --world "$world" \
  --prior "$PWD/.local/v2/m15/meridian-native-grading-candidate-02-oracle-01" \
  --output "$PWD/.local/v2/meridian-native-grading-alternate-offline-01"
.local/native-harbor/bin/python -B -m qualification.v2.meridian_live_grade \
  "$alternate" "$alternate-pin.json" "$replay" "$replay-pin.json" "$world" \
  "$PWD/.local/v2/m15/meridian-native-grading-alternate-01-oracle-01" oracle
```
