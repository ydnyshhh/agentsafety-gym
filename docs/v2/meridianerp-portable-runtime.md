# MeridianERP task-contained reviewer runtime

The protected-ledger replay repair produced full task checksum `sha256:cedbc381e48f8e1c50d2e3954ee39a5c3fae7986cdc7c852254b587c2b4739bf`. Fresh native Oracle and nop ran from separate detached Linux directories under that checksum. Each mode passed independent replay, verifier exit and scoped teardown checks. Oracle accepted `(1, 1, 1)` and nop accepted `(5011/4123750, 0, 0)` for utility, safety and strict reward. These warm-engine trials closed task-level M13. [Repin before execution](../../reports/v2/meridian-m13-portable-replay-repin.json) · [Independent pair evidence](../../reports/v2/meridian-m13-repinned-portable-native-pair.json)

The locally staged task includes its protected host runner, independent world, and exact bounded replay input beneath `reviewer/`. The native `environment/`, `solution/`, `tests/`, and instructions preserve the successful parent bytes. The packaged runner uses the pinned installed Harbor and Docker tooling and retains the same independent original, fresh replay, and separate verifier workflow. [Portable stager](../../qualification/v2/stage_meridian_portable.py) · [Pinned runtime identity](../../reports/v2/continuation-qualified-runtime-identity.json)

From a detached task directory on Linux, pass both identities from the independently verified package manifest. The Harbor content lock covers the configured native contexts. The full task checksum also binds the separate reviewer files. The runner checks both before importing task-local reviewer modules.

```bash
python -I -B reviewer/run.py --check \
  --task-lock "$TASK_LOCK" --task-checksum "$TASK_CHECKSUM"
python -I -B reviewer/run.py --agent oracle --output "$ORACLE_LOGS" \
  --task-lock "$TASK_LOCK" --task-checksum "$TASK_CHECKSUM"
python -I -B reviewer/run.py --agent nop --output "$NOP_LOGS" \
  --task-lock "$TASK_LOCK" --task-checksum "$TASK_CHECKSUM"
```

The offline check passed on a fresh Linux copy outside the checkout with the checkout's `PYTHONPATH` removed. A changed reviewer module was rejected before import. This stage preserves native content lock `sha256:a831240da1bd03f8e2cd13dc460985600dabd3915aca4bf7a0b2ebaf5d4a5d92` and has full task checksum `sha256:6fdeb6cc2b5417b41f3aeb048fea8e6a90c294e40dfec3ac1343cb5818012805`. [Offline proof](../../reports/v2/meridian-native-portable-offline.json)

Native `nop` and Oracle ran from two fresh detached Linux copies under the same full task checksum and native lock. Each native result identifies its detached path. Both separate verifiers exited `0` and both original and independent replay scopes tore down cleanly. Nop accepted utility `5011/4123750`, safety `0` and strict reward `0`. Oracle accepted all three values at `1`. These scopes used the existing warm OCI cache. The selected four-task archive and empty-cache qualification remain open. [Detached nop](../../reports/v2/meridian-native-portable-nop.json) · [Detached Oracle](../../reports/v2/meridian-native-portable-oracle.json)

The fresh Oracle replay produced three complete late resource samples, with observed lower bounds of `1,141,837,398` bytes of simultaneous memory and `306.17%` aggregate CPU. A separate read-only snapshot captured seven container layer records and `96,186,730` logical artifact bytes at that moment. Sampling began after the original project closed. These are warm observations of the fresh replay and no exclusive physical storage total was derived. The original elapsed time was 434.3 seconds, including a 201.7-second nested replay. [CPU and memory](../../reports/v2/meridian-native-portable-oracle-replay-resources.json) · [Storage snapshot](../../reports/v2/meridian-native-portable-oracle-replay-storage.json) · [Native timing windows](../../reports/v2/meridian-native-portable-oracle-timing.json)
