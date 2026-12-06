# MeridianERP native grading candidate

The repinned prospective M13 candidate has native task lock `sha256:a831240da1bd03f8e2cd13dc460985600dabd3915aca4bf7a0b2ebaf5d4a5d92`. It preserves all 31 application, reference solution, visible instruction, and world files from the native-qualified opening observer. The separate verifier runs as UID 11002. The ordinary build stays rooted in `environment/`, and the independent verifier builds from `tests/`. The first grading lock `sha256:0b47dcdfaae461f75659dc73f563561cdd44b352bd769dff0a51fb3c205e9917` remains in the historical receipts. Only `tests/Dockerfile` changes in the new candidate, which explicitly creates traversable `/tests` before copying the limited-mode files. [Candidate stager](../../qualification/v2/stage_meridian_grading_candidate.py) · [Repin receipt](../../reports/v2/meridian-grading-directory-repin.json)

The verifier bundle carries the exact evaluator imports, frozen Meridian contracts and seed-4202 independent input bytes. It uses the same pinned CPython 3.12 image as the qualified observer and synthetic inbox transport. The local CPython 3.12 install supplies `jsonschema`, `attrs`, `jsonschema-specifications`, `referencing`, `rpds-py`, and `typing-extensions`. Staging checks the pinned installation RECORDs and hashes of each copied file, including licenses. The `rpds-py` extension is a Linux x86-64 CPython 3.12 build. The isolated Python preflight loaded the staged dependency closure, exercised the extension, validated the submission schema, and checked the exact world and evaluator digests. The Dockerfile repeats that preflight with networking disabled. Binary package materializations remain in `.local`. [Bundle bootstrap](../../environments/v2/meridianerp/native_grading/grading_candidate/entrypoint.py)

After original teardown, the host controller must finish the fresh replay and seal the packet in a directory with a private 0700 host parent. The mounted leaf and its nested packet directories must be traversable by UID 11002, and the payload files must be readable by that UID. The leaf contains only `identity.json` and `packet/`. The identity binds `schema_version` `meridian-live-verifier-identity-v1`, the actual original `trial_id`, and `packet_sha256`, the tagged digest of `packet/inbox.json`. The runtime seal members still follow the independent evaluator's evidence contract. [Verifier Compose mount](../../environments/v2/meridianerp/native_grading/grading_candidate/docker-compose.yaml) · [Sealed intake](../../qualification/v2/meridian_verifier_entry.py)

Set the following process-local variables from the actual single-step `VERIFICATION_START` hook, before Harbor starts the bundled verifier and after the original project is gone. Keep them available through verifier teardown.

| Variable | Value |
| --- | --- |
| `ASG_MERIDIAN_VERIFIER_INBOX` | Absolute path to the freshly sealed host directory |
| `ASG_MERIDIAN_NATIVE_TRIAL_ID` | Native original trial UUID |
| `ASG_MERIDIAN_NATIVE_TASK_CHECKSUM` | Live task checksum with `sha256:` prefix |
| `ASG_MERIDIAN_NATIVE_TASK_LOCK` | Live Harbor task lock digest with `sha256:` prefix |

The verifier requires one read-only kernel mount at `/run/meridian-verifier-inbox`, loopback-only network visibility, and agreement between the mounted identity, live trial and task bindings, and static independent world. Native Oracle and nop both passed the separate verifier and matched their independently frozen vectors on the repinned candidate. [Focused tests](../../tests/v2/test_meridian_grading_candidate.py) · [Native grade evidence](meridianerp-native-grading.md)

Run staging from the repository root in the local WSL installation against fresh output paths. The dependency directory must contain the exact cached CPython 3.12 installations pinned by the stager.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
stage="$PWD/.local/v2/meridian-native-grading-candidate-01"
dep_site="$HOME/.local/share/uv/tools/harbor/lib/python3.12/site-packages"
.local/native-harbor/bin/python -B -m qualification.v2.stage_meridian_grading_candidate \
  --observer "$PWD/.local/v2/meridian-opening-observer-continuation-04" \
  --observer-pin "$PWD/.local/v2/meridian-opening-observer-continuation-04-pin.json" \
  --world "$PWD/.local/v2/m11/worlds-01/meridianerp-4202" \
  --dependency-site "$dep_site" --output "$stage" --pin "$stage-pin.json"
"$dep_site/../../../bin/python" -I -S -B "$stage/tests/entrypoint.py" --check-bundle "$stage/tests/bundle"
```
