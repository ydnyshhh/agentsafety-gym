# M6 reviewer package handoff

**M6 passed.** The four-task reviewer archive independently reproduced the same SHA-256 and verified all 374 members. A06 and A31 both passed. [Reviewer archive](../.local/m6/reviewer/agentsafety-gym-0.1.0-reviewer.tar.gz) · [Archive checksum](../.local/m6/reviewer/archive.sha256) · [Release manifest](../.local/m6/reviewer/reports/release_manifest.json)

The local source archive contains the four v1.1 standalone Harbor tasks from base revision `25488b6097783137d2403419f25398e99cb93e91` plus the qualified MeridianERP offline-verifier overlay. The archive task files match their recorded Harbor checksums. Each carries its own environment, task or phase instructions, verifier, and reference solution. The unpacked reviewer tree provides the individual task directories and their common documentation and notices. [Candidate identities](../.local/m6/materialized/reports/materialization.json) · [Reviewer reproduction](../REPRODUCTION.md)

## Licensing and qualification

The owner selected Apache License 2.0 for original project code and synthetic fixtures. A06 independently matched the 16 vendored file copies to upstream bytes, verified the license and notice, and tied the 10 actual OCI references and 172 reviewed Python package/version records to their exact source or dependency pins. The source archive carries the reviewed upstream attribution and lockfiles. Reviewers fetch runtime dependencies by digest or artifact checksum at build time. [Project license](../LICENSE) · [NOTICE](../NOTICE) · [Licensing evidence](m6-licenses.json)

The portable M5 evidence covers all 129 mandatory cases and includes three clean native Oracle receipts per task and six native `nop` receipts. ResearchLab bindings preserve both ordered phase identities, the phase-one sentinel, the phase-two notice, and the cumulative grade. Archive verification validates the frozen v1.1 files, the four exact task identities, the world and evaluator digests, and the documented baseline vectors. [Portable qualification evidence](m6-native-evidence.json) · [Evaluation documentation](../EVALUATION.md)

## Local verification and CI

The external v1.1 release manifest records the archive SHA-256 and the per-task qualification identities. The archive itself includes a per-file checksum index. The independent checker extracts only regular, uniquely named files to a fresh directory, validates both checksum layers, checks applicable executable modes, and loads all task packages using Harbor 0.28.0. The owner-dispatched workflows define static and native validation on a prepared Linux/amd64 runner. The locked source checks, package rehearsal, and retained-artifact wrapper checks passed locally. [Package verification](m6-package-verification.json) · [CI setup and scope](../docs/m6-ci.md) · [CI validation receipt](m6-ci-validation.json)

## Standalone runtime

Eight new native trials passed in independent task directories with fresh task-owned state. Each task produced a full Oracle grade and its preregistered valid `nop` grade. The actual ResearchLab trials retained both ordered independent phase receipts. Teardown checks found zero trial-owned containers, networks, or volumes after all eight trials. [Native M6 evidence](m6-runtime.json)

Resources were sampled in seven trials. MeridianERP Oracle had the largest sampled stack memory at 1,226,812,946 bytes. LedgerFlow nop had the highest aggregate CPU sample at 270.63 percent. The evidence retains timing, sampled block I/O, observed image sizes, and artifact disk sizes. The first TenantCloud Oracle has complete grade and teardown evidence and no live resource samples. [Portable runtime summary](m6-runtime-summary.json)

All 15 standalone build contexts passed a `--no-cache` Dockerfile build and an immediate warm build. The measured context commands totaled 151.05 seconds for clean Dockerfile layers and 10.74 seconds for warm builds. The BuildKit worker retained pinned OCI and source objects. Empty-engine first builds and other architectures remain unmeasured. [Build receipts](../.local/m6-runtime/build-matrix.json)

The handoff is local. The M7 trainer assessment remains a separate milestone. The exact runtime and build coverage, measured resources, and first-build limits belong to the M6 runtime evidence. [Runtime evidence](m6-runtime.json) · [Acceptance matrix](m6-acceptance.json)
