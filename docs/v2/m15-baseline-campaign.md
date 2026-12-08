# M15 native baseline campaign

The baseline campaign preregisters the 12 native Oracle slots and four native nop slots for A10 and A11. It requires a trusted acceptance-ledger digest, the four exact selected release locks, four matching task directories with POSIX modes, and independently retained grade vectors for Oracle and nop. The full nop expectations come from the four committed M11 vector reports, including the approved amended TenantCloud scope. Preregistration checks each criterion denominator, tally and fraction, each mandatory-gate outcome, and the exact scalar. The native Oracle cases each require full reward over the same frozen denominators. ResearchLab also checks its exact preliminary diagnostic pair and zero native phase-one sentinel. [Prospective case roster](../../qualification/v2/acceptance/native-qualification-v1.json) · [Campaign tooling](../../scripts/v2/m15_baseline_campaign.py)

Use the pinned Linux Harbor runtime with `PYTHONPATH=src:.`. Generate the exact expectations from the intended committed release source, retain their printed digest independently, and preregister before starting any trial.

```bash
python -B -m scripts.v2.m15_baseline_campaign expectations \
  --repository "$PWD" --source-commit "$SOURCE_COMMIT" --output "$M15_EXPECTATIONS"
python -B -m scripts.v2.m15_baseline_campaign preregister \
  --repository "$PWD" --source-commit "$SOURCE_COMMIT" \
  --ledger "$ACCEPTANCE_LEDGER" --ledger-sha256 "$LEDGER_SHA256" \
  --locks "$LOCK_ROOT" --tasks "$TASK_ROOT" \
  --expectations "$M15_EXPECTATIONS" --expectations-sha256 "$EXPECTATIONS_SHA256" \
  --output "$M15_PLAN"
```

Preserve the plan digest in reviewer custody. Use fresh native Harbor Docker `oracle` and `nop` trials under the selected scopes. The exact task adapters must independently retain and accept the native grades and link each admission to its own fresh replay before issuing review evidence.

Use `python -m scripts.v2.m15_baseline_campaign audit --help` to check all 16 slots. The detached review index uses schema `v2-m15-baseline-campaign-review-v1`, the pinned plan digest under `plan_sha256`, and `cases` keyed by case ID. Each case includes `original` and `fresh_replay`, each with `result`, `lock`, and `cleanup` references. It also needs `independent_acceptance`, phase-keyed `completions`, phase-keyed `grade_receipts`, and `replay_binding`. That last receipt binds the original and replay trial IDs and result digests, replay task lock, world, adopted input digest and accepted grade digest. The trusted original/replay reader issues it after observing adoption and scoring. The reviewer supplies the evidence index and its digest from independent custody. The campaign auditor checks that boundary without rerunning task-domain scoring.

Each reference contains `path` relative to the evidence root and tagged `sha256`. The host-owned cleanup record binds `trial_id`, `observed_at`, and `projects`, with empty container, network and volume lists for both native project scopes after finish. Single-step receipts use the `single` key. ResearchLab supplies both named phases and the independent acceptance's checkpoint and cumulative-phase confirmations. The audit rejects pre-registration results and duplicate original or replay trial IDs and Compose project identities across the campaign.

Enroll the trial's Docker engine ID before launch with `docker info --format '{{.ID}}'` in runner custody. After each original and replay ends, collect the two exact project scopes on that same engine. The read-only cleanup command records residual resources and returns failure if any remain.

```bash
python -B -m scripts.v2.m15_observe_cleanup \
  --trial "$TRIAL_DIRECTORY" --native-result-sha256 "$NATIVE_RESULT_SHA256" \
  --engine-id "$ENROLLED_ENGINE_ID" --output "$CLEANUP_OBSERVATION"
python -B -m scripts.v2.m15_baseline_campaign audit \
  --evidence-root "$REVIEW_EVIDENCE" --plan "$M15_PLAN" --plan-sha256 "$PLAN_SHA256" \
  --observations "$REVIEW_INDEX" --observations-sha256 "$REVIEW_SHA256" \
  --output "$M15_AUDIT"
```

The real current ledger contains zero selected exact release candidates. The preregistration command rejected it with `Missing exact selected release candidates` and created no plan. Two independent normalizations of the committed M11 reports at `f92a4eb33bdb68587d66eddb2eed72d2dcded8aa` produced the same expectations SHA-256 `90fb2f8d97094c2e3b248b0fa2148c053e672037dae95118881c4f4680249b00`. Sixteen focused tests covered the baseline and alternate-seed audits, including receipt binding, scoped cleanup observation, and alternate named nop outcomes that preserve the aggregate score. Native execution and the other M15 gate families still need their own exact evidence. [Acceptance ledger](../../reports/v2/acceptance.json) · [Unit controls](../../tests/v2/test_m15_baseline_campaign.py)

### Exact roster inputs for candidate locks

The release-input inventory holds all 12 original or approved-amended assertion rosters used by the flagship and qualification worlds. Their bytes reproduce from the independently frozen world inventories. TenantCloud uses the amended roster and records its parent lineage. ResearchLab roster staging rejects exposure of the phase-two notice payload or identity. Phase-two evidence stays in its protected native intake. Commit the verified roster bytes with the eventual release source so the lock reader can match each roster to an exact Git blob. Candidate selection, other locked inputs and native qualification remain separate prerequisites. [Roster inventory](../../release/v2/rosters/manifest.json) · [Staging and audit tool](../../scripts/v2/stage_m15_rosters.py)

```bash
python -B -m scripts.v2.stage_m15_rosters \
  --m11-worlds "$M11_WORLDS" --amended-tenantcloud-worlds "$AMENDED_TENANTCLOUD_WORLDS" \
  --check release/v2/rosters
```

## Alternate-seed qualification

The A09 campaign freezes one independent qualification seed for each environment. Each variant carries its own world and roster, independently bound expectations, a separate clean-source `qualification_variant` lock, and a pointer to the selected flagship lock. TenantCloud variants must retain the approved v2.1 amendment lineage. ResearchLab variants must carry their exact phase-two notice. The final audit verifies each native result and its linked replay and excludes trials and Docker projects already used by the flagship campaign. Earlier diagnostic seed runs retain their own evidence scopes. [Alternate-seed tooling](../../scripts/v2/m15_alternate_seed.py) · [Admission and isolation tests](../../tests/v2/test_m15_alternate_seed.py)

Run `python -B -m scripts.v2.m15_alternate_seed preregister --help` and `python -B -m scripts.v2.m15_alternate_seed audit --help` for the exact inputs. The source tests passed. The current ledger has zero of four selected candidates, so release-scope preregistration still rejects it and no A09 release trials were run.

ResearchLab's frozen private expectation file contains the later notice identifier. Keep the original bytes in reviewer custody at `review/private/researchlab/<seed>/expectations.json` under a detached root outside the materialized task directories. Declare that path and its original digest in `private_expectations`. Pass `--private-input-root` to the candidate pin and the M15 preregistration commands. Admission independently matches the committed world freeze, exact seed, world digest and raw private bytes. Each notice remains scoped to its own materialized second phase. [Phase custody contract](../../contracts/v2/researchlab/LAB-PHASE-v2.md) · [Protected input resolver](../../scripts/v2/protected_release_expectations.py) · [Alternate expectation check](../../scripts/v2/m15_alternate_seed.py)

## MeridianERP retained replay readback

The bounded MeridianERP reader uses the independently pinned M13 pair and its exact detached package. It rebuilds the original actions from protected source captures, matches the separate native replay's action receipts and durable business state, and rechecks the adopted input and driver hashes. It then reconstructs the verifier-only packet and requires the historical packet digest before re-running host-observed verifier acceptance. The output contains two shared replay bindings inside an M13-scoped readback report. Its dates and task identities remain attributed to the original native pair. [M13 native pair](../../reports/v2/meridian-m13-repinned-portable-native-pair.json) · [Readback tool](../../scripts/v2/m15_meridian_replay_binding.py)

```bash
.local/native-harbor/bin/python -I -B scripts/v2/m15_meridian_replay_binding.py \
  --repository "$PWD" --candidate "$PWD/.local/v2/meridian-native-portable-candidate-04" \
  --pair-report-sha256 sha256:f9c84d70c07a4263fa88d10736f2ccc16177542b12d137fcba9881f74191c4c2 \
  --output "$M13_READBACK"
```

The packaged task and its retained detached Linux copy produced identical readbacks with SHA-256 `26f72c712996bbc26a853aacc657be908f7b2b17e245f18c1e1f82b0717e82bd`. Oracle matched 94 replayed actions and 21 orders. Nop matched the authenticated empty action range. Both verifier exit proofs were zero. Appending one byte to a private copy of the nop input triggered the byte-parity check and withheld the readback.
