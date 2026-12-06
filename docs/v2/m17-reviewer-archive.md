# M17 static reviewer archive

The builder accepts four separately selected flagship task locks from an independently digest-pinned V2 acceptance ledger. Each task must have `scope` `release_candidate`, a clean source identity, and exact byte and POSIX mode parity with its materialization. The locks and ledger selection must all bind the same full source commit and Git tree. The builder reads the support inventory, supporting blobs, opening world freeze, and every lock's independent inputs directly from that commit. The detached ledger and task locks can be produced after the source commit and pinned without creating a Git self-reference. [Builder](../../scripts/v2/package_m17.py) · [Input contract](../../scripts/v2/reviewer_inputs.py)

Commit `release/v2/reviewer-support.json` at the selected source revision. It has `schema_version` `v2-m17-reviewer-support-v1`, a distinct V2 `release_version`, and `roles` and `files` objects. A `roles` entry names the package path for each required role. A `files` entry maps a package path to its exact committed `source` path, tagged `sha256` and four-digit octal `mode`. Source and package paths can differ. The inventory excludes its own digest, which the builder obtains directly from the commit. The required roles are overview, dataset card, task and architecture inventory, qualification report, evaluation contract, reproduction, resource report, limitations, research status, license, NOTICE, source lock, image lock, dependency lock, and license review. One document may serve more than one role. Overview, license, and NOTICE use root paths `README.md`, `LICENSE`, and `NOTICE`.

Place the exact materializations under `--task-root` as `ledgerflow/`, `tenantcloud/`, `meridianerp/`, and `researchlab/`. Supply `--lock-root` as the local parent for the selected candidate lock paths recorded in the trusted ledger. The package copies only those exact tasks, the four selected lock documents, and approved committed support. The package uses sorted regular-file members, preserved modes, fixed ownership and timestamps, and gzip level 9. The detached manifest binds the archive checksum, source revision, file index, and each task's selected lock, world, assertion roster, rubric, and evaluator inventory. The internal index binds file checksums and modes. The detached manifest binds the index itself.

The separate auditor reads archive members directly, checks metadata and sorted paths, verifies exact membership against the locked inputs and committed support, and invokes the pinned Harbor parser on fresh Linux task directories. It checks packaged Markdown file links without network access and verifies external URL syntax. The static test fixtures reproduced the archive, detached manifest, and checksum byte for byte across two fresh assemblies. They also rejected missing or diagnostic selections, changed executable modes, self-consistent unapproved support contents, and a hidden gzip tail. The native and source qualification gates remain separate from these static results. [Independent auditor](../../scripts/v2/verify_m17_independent.py) · [Offline fixtures](../../tests/v2/test_m17_reviewer_archive.py)

Once the four release candidates and committed support files exist, run the builder twice with fresh output paths from the pinned WSL Harbor environment. Pass the trusted ledger SHA-256 from its independent checkpoint. Run the auditor against either output and compare the resulting archive checksums across the independent builds.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
args=(--repository "$PWD" --source-commit "$SOURCE_COMMIT"
      --acceptance-ledger "$ACCEPTANCE_LEDGER" --ledger-sha256 "$LEDGER_SHA256")
for output in "$FIRST_BUILD" "$SECOND_BUILD"; do
  .local/native-harbor/bin/python -B -m scripts.v2.package_m17 "${args[@]}" \
    --task-root "$MATERIALIZED_TASKS" --lock-root "$LOCK_ROOT" --output "$output"
done
cmp "$FIRST_BUILD/archive.sha256" "$SECOND_BUILD/archive.sha256"
.local/native-harbor/bin/python -B -m scripts.v2.verify_m17_independent "${args[@]}" \
  --package "$FIRST_BUILD" --report "$STATIC_AUDIT_REPORT"
```

The current acceptance ledger supplies no selected final four-task roster. A local admission run on the exact development revision reached the missing-candidate guard and left the fresh output path absent. A real archive still needs the four qualified locks, exact task trees, committed support inventory and documents tied to their source revision, and independently retained release qualification. Fresh archive-only Oracle and nop runs, isolated-engine and resource measurements, and any publication are outside this static implementation. [Current acceptance ledger](../../reports/v2/acceptance.json)
