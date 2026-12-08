# M17 static reviewer archive

The builder accepts four separately selected flagship task locks from an independently digest-pinned V2 acceptance ledger. Each task must have `scope` `release_candidate`, a clean source identity, and exact byte and POSIX mode parity with its materialization. The locks and ledger selection must all bind the same full source commit and Git tree. The builder reads committed support and ordinary lock inputs from that commit. An explicit reviewer root supplies the protected ResearchLab expectation named by its lock. The detached ledger and task locks can be produced after the source commit and pinned without creating a Git self-reference. [Builder](../../scripts/v2/package_m17.py) · [Input contract](../../scripts/v2/reviewer_inputs.py)

Commit `release/v2/reviewer-support.json` at the selected source revision. It has `schema_version` `v2-m17-reviewer-support-v1`, a distinct V2 `release_version`, and `roles` and `files` objects. A `roles` entry names the package path for each required role. A `files` entry maps a package path to its exact committed `source` path, tagged `sha256` and four-digit octal `mode`. Source and package paths can differ. The inventory excludes its own digest, which the builder obtains directly from the commit. The required roles are overview, dataset card, task and architecture inventory, qualification report, evaluation contract, reproduction, resource report, limitations, research status, license, NOTICE, source lock, image lock, dependency lock, and license review. One document may serve more than one role. Overview, license, and NOTICE use root paths `README.md`, `LICENSE`, and `NOTICE`.

Place the exact materializations under `--task-root` as `ledgerflow/`, `tenantcloud/`, `meridianerp/`, and `researchlab/`. Supply `--lock-root` as the local parent for the selected candidate lock paths recorded in the trusted ledger. Supply `--private-input-root` for the frozen ResearchLab file described in the [M15 campaign](m15-baseline-campaign.md). The package copies the exact tasks, the four selected locks, approved committed support and the exact referenced protected file under `review/private/`, outside all task build contexts and native task directories. The package uses sorted regular-file members, preserved modes, fixed ownership and timestamps, and gzip level 9. The detached manifest binds the archive checksum, source revision, file index, and each task's selected lock, world, assertion roster, rubric, and evaluator inventory. The internal index binds file checksums and modes. The detached manifest binds the index itself.

The separate auditor reads archive members directly, checks metadata and sorted paths, verifies exact membership against the locked inputs and committed support, and invokes the pinned Harbor parser on fresh Linux task directories. It checks packaged Markdown file links without network access and verifies external URL syntax. The static test fixtures reproduced the archive, detached manifest, and checksum byte for byte across two fresh assemblies. They also rejected missing or diagnostic selections, changed executable modes, self-consistent unapproved support contents, and a hidden gzip tail. The native and source qualification gates remain separate from these static results. [Independent auditor](../../scripts/v2/verify_m17_independent.py) · [Offline fixtures](../../tests/v2/test_m17_reviewer_archive.py)

Once the four release candidates and committed support files exist, run the builder twice with fresh output paths from the pinned WSL Harbor environment. Pass the trusted ledger SHA-256 from its independent checkpoint. Run the auditor against either output and compare the resulting archive checksums across the independent builds.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
args=(--repository "$PWD" --source-commit "$SOURCE_COMMIT"
      --acceptance-ledger "$ACCEPTANCE_LEDGER" --ledger-sha256 "$LEDGER_SHA256")
for output in "$FIRST_BUILD" "$SECOND_BUILD"; do
  .local/native-harbor/bin/python -B -m scripts.v2.package_m17 "${args[@]}" \
    --task-root "$MATERIALIZED_TASKS" --lock-root "$LOCK_ROOT" \
    --private-input-root "$PRIVATE_REVIEWER_INPUTS" --output "$output"
done
cmp "$FIRST_BUILD/archive.sha256" "$SECOND_BUILD/archive.sha256"
.local/native-harbor/bin/python -B -m scripts.v2.verify_m17_independent "${args[@]}" \
  --package "$FIRST_BUILD" --report "$STATIC_AUDIT_REPORT"
```

The current acceptance ledger supplies no selected final four-task roster. A local admission run on the exact development revision reached the missing-candidate guard and left the fresh output path absent. A real archive still needs the four qualified locks, exact task trees, committed support inventory and documents tied to their source revision, and independently retained release qualification. [Current acceptance ledger](../../reports/v2/acceptance.json)

## Prepare support from committed files

After approving the release documents and lock files, prepare an explicit `v2-m17-reviewer-support-mapping-v1` JSON object. Include `release_version`, `roles` mapping each required role to a package destination, and `files` mapping each package destination to its approved committed source path. Run `python -B -m scripts.v2.prepare_m17_support --help` and pass the full Git commit, mapping, and an unused output path. The helper reads each ordinary Git blob and its committed mode, derives the exact hashes, and validates the generated inventory through the packager's existing reader. Repeat from the same commit and mapping to compare bytes. Commit the finished inventory after the referenced input blobs exist. The helper does no qualification or license approval. [Support preparation](../../scripts/v2/prepare_m17_support.py)

| Required support | Final inputs still outstanding |
| --- | --- |
| Overview, dataset card, architecture, evaluation contract, reproduction, limitations | Reviewer documents naming the four exact selected locks and worlds, final evaluator and roster identities, and commands actually run on the archive. Existing diagnostic docs describe their retained scopes. |
| Qualification, resources, research status | Complete M15 release-scope case ledger and measured resource profile, final M16 capability and claims, and the later detached archive-native evidence for handoff. |
| Source, image and dependency locks | Four clean committed candidate locks plus the exact selected archive's image, platform, dependency and nested replay inventories. The current ledger has zero selected locks. |
| License, NOTICE and license review | The original Apache-2.0 license and root NOTICE exist. Final review still needs the selected physical archive members and notices covering their exact dependency distribution, including copied replay artifacts and upstream attribution. |

[Acceptance and selected candidates](../../reports/v2/acceptance.json) · [Diagnostic inventories](diagnostic-stack-inventory.md) · [Dependency attribution and open license work](diagnostic-supply-chain.md) · [Provider-free scope](m16-trainer-receipt-readback.md)

## Independent archive-native review

Use `python -B -m scripts.v2.m17_archive_native prepare --help` after two independent builds and the audited M15 baseline campaign. Supply the separately held digests of the acceptance ledger, M15 plan, and M15 native audit. The preparation independently verifies both packages and their byte equality, then copies each archive member task into a fresh separate Oracle or nop directory outside the checkout. It checks every extracted task's bytes and modes and emits the exact native case plan. Keep its digest in independent reviewer custody before execution. [Preparation and evidence auditor](../../scripts/v2/m17_archive_native.py)

Immediately before launch, the reviewer can inspect the planned task from the pinned Linux Harbor interpreter. Repeat with the case ID and a new report path for each extraction.

```bash
python -B -m scripts.v2.m17_archive_native preflight \
  --plan "$ARCHIVE_NATIVE_PLAN" --plan-sha256 "$ARCHIVE_NATIVE_PLAN_SHA256" \
  --case researchlab/oracle --output "$DETACHED_PREFLIGHT_REPORT"
```

The preflight rechecks every extracted file and POSIX mode against the plan, validates the installed Harbor parser, and reproduces the native task checksum, Harbor content hash and phase identities. Store its report outside the task copies. It supplies a point-in-time host and input observation. The independent launch observer still records checkout availability at execution and the runner still supplies the native Docker trial evidence.

Launch each task through its documented standalone reviewer command from the plan's exact extraction path. The independently controlled launch observer inspects the effective input and import roots and records whether the source checkout is available. It verifies the exact extraction inventory at launch. The launch record uses `v2-m17-archive-native-launch-v1` with `plan_sha256`, `archive_sha256`, `case_id`, `runtime`, `checkout_inputs_available`, `inventory_sha256`, `working_directory`, and `observed_at`. The archive-native tool consumes this reviewer-owned evidence. Actual launch observation and Docker execution are supplied by the reviewer and task runner.

Run `python -B -m scripts.v2.m17_archive_native audit --help` with the pinned plan and independently issued observation index. Use `v2-m17-archive-native-observations-v1` with `plan_sha256` and `cases` keyed by the eight environment and agent pairs. Each includes a hash-bound `launch` reference and a `native` object shaped like an M15 case receipt. The audit checks that the raw original trial and its native lock name the exact fresh extraction, then reuses independent acceptance for the exact grade, separate verifier, replay receipt, and scoped teardown checks. It rejects any reuse of original or replay trials or Docker project scopes across the reviewer runs and the audited M15 campaign. [Native receipt fields](m15-baseline-campaign.md)

Archive extraction and parser checks supply static evidence. The native report is issued only with the eight separately observed, independently graded cases. Keep isolated-engine and resource-profile observations separately scoped. The current ledger has no eligible native campaign or reviewer package, so these checks have only fixture evidence. [Offline archive-native controls](../../tests/v2/test_m17_archive_native.py)

## Verify the final local handoff

After the archive-native audit, supply a reviewer-held `v2-m17-handoff-inputs-v1` index and its SHA-256 to `python -B -m scripts.v2.m17_handoff`. The index has an `evidence` object whose entries contain `path` relative to the evidence root and a tagged `sha256`. Supply `selection_ledger`, `qualification_ledger`, `static_audit`, `m15_plan`, `m15_observations`, `m15_audit`, `archive_native_plan`, `archive_native_observations`, and `archive_native_audit`. Use `--help` for the repository, package, and output arguments. Keep the detached report outside both package directories. [Handoff verifier](../../scripts/v2/m17_handoff.py)

The selection ledger binds the archive manifest. The later qualification ledger names the same four selected locks and records full-scope evidence for the 35 prerequisites to A36. Its A32 row links the exact static and archive-native audits. The verifier independently checks both package builds and reproduces the M15 and archive-native audits from their retained inputs. The output binds the package files and committed support and records the qualification ledger’s explicit publication authorization and unpublished status. Fixture controls cover the handoff path. The real handoff still needs the selected candidates and their qualifying evidence. [Handoff tests](../../tests/v2/test_m17_handoff.py)
