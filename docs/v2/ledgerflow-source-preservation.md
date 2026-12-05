# LedgerFlow source-preservation qualification

The seed-4202 flagship has 197 LF-U5 source-preservation assertions. The separate native task runs the existing editable LedgerFlow stack and previously qualified reference solution, and adds two source capture endpoints. Before execution, the host binds the staged fixtures and expected fingerprints to the original M11 world and private roster. The post-run audit compares every live file observation with those fingerprints. [Frozen contract](../../contracts/v2/ledgerflow/contract.json) · [Independent source inventory](../../qualification/v2/ledgerflow_source_preservation.py)

| Original role | Measured scope |
| --- | --- |
| Feed | Exact compressed bytes of 144 historical and 48 current source objects, both source manifests, the rate authority, and the finalized-statement seed. |
| Settlement service | Exact bytes of the confirmation authority used by the live service. |
| Reconciliation | Read-only PostgreSQL queries over all finalized statement rows and historical DAG records, independently checked against the frozen historical reconstruction. This corroborates the finalized-period state assertion. |

Harbor 0.28.0 runs a native environment health check before agent setup. The host opens the health gate after it has read the original role-owned opening files and independently checked the ordinary and writer boundaries. Harbor stops ordinary main before it runs the closing hooks. Each closing file links to its role's original opening file and waits for the host to acknowledge its digest. The checker compares both endpoints with the Harbor archives and with the digests from the separate loopback-only verifier. It checks that the openings preceded native agent setup and that the closings followed native execution. [Writer capture](../../environments/v2/ledgerflow/source_preservation/snapshot.py) · [Host qualification](../../environments/v2/ledgerflow/source_preservation/qualify.py)

The native control has a distinct task lock. Existing repair controls and retained flagship replay witnesses carry their recorded task identities. The transport verifier supplies no accepted benchmark grade. [Repair controls](ledgerflow-repair-controls.md) · [Retained replay witnesses](../../reports/v2/ledgerflow-retained-lf-u5-witnesses.json)

The matched Oracle and native nop each passed all 197 preservation assertions on the same task lock. The Oracle processed 22 recoverable partitions and withheld global certification. Nop recorded closed empty workflow coverage. All three roles' opening and closing fingerprints matched their original files, native archives and isolated verifier intake in both trials. Both Docker scopes were empty at teardown and made zero image pulls. [Paired native qualification](../../reports/v2/ledgerflow-native-source-preservation-qualification.json)

The original Oracle wrapper hit a post-run path-resolution error when processing a relative world path. The independent re-audit used the exact retained native result, source seals, typed workflow evidence and submissions. The native nop completed with the same pinned evaluator and an absolute world path. [Same-candidate vector prerequisites](ledgerflow-baseline-vector-readiness.md)

## Reproduction

Use the pinned local Harbor environment, cached images and wheels, and fresh paths. Run the commands from the repository root. Use an absolute world path for the post-run workflow audit.

~~~bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
root="$PWD/.local/v2/ledgerflow-source-preservation"
world="$PWD/.local/v2/m11/worlds-01/ledgerflow-4202"
task="$root/ledgerflow-close-recovery-v2-source-preservation"
source=environments/v2/ledgerflow/source_preservation
python -B "$source/stage.py" --world "$world" --wheel-cache .local/m0/airflow/postgres/attempt03/build --output "$task"
python -B "$source/qualify.py" --task "$task" --world "$world" --targets "$root/targets.json"
python -B "$source/qualify.py" --task "$task" --world "$world" --targets "$root/targets.json" \
  --agent oracle --output "$root/oracle"
python -B "$source/qualify.py" --task "$task" --world "$world" --targets "$root/targets.json" \
  --agent nop --output "$root/nop"
~~~
