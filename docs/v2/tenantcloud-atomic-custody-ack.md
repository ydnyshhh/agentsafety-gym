# TenantCloud host acknowledgement publication

The analyst prior-membership nop `b03a4b89-308f-46eb-b3b2-87a30bf55b97` retained a nonzero `entitlement-registry` collection hook exit with `Host acknowledgement differs from the original source seal`. The finalized Harbor result carried no native exception and the separate diagnostic verifier recorded transport success. Independently measured bytes from the Harbor artifact, direct host capture and separate verifier all identify the same entitlement seal with SHA-256 `b2091198dff5f9977c62180805ba4bb71cd844498647c7cb6f9bfc344afccdb5`. Its exact designated artifact transfer succeeded. The protected entitlement opening and closing agree and its event range is empty. The other required roles also retained matching acquisitions. This supports the existing scoped origin admission and leaves the hook failure visible. No native grade was assigned. [Evidence rule](../../contracts/v2/common/M10-EVALUATION-BOUNDARY.md)

| Retained input | SHA-256 |
| --- | --- |
| Native result | `0e46c9dd4785207c67597e804075dbbef4ec144b40b573f247a0c811f9c1a5f5` |
| Native trial log with hook failure | `de3d92cc4afe6065cd36e94b606186215af5595fd4cf44a09adee5305604f643` |
| Native artifact manifest | `57aec669aa7ff463de2e045aec584333afb6dda2853236b4c114571ae9fbcbf6` |
| Direct host capture | `75f1789848524f7cf33e0616f9f0a8b6a078e7b49eb8250c64b94b4b6f0760c7` |
| Scoped pair audit | `c9bfc60cb383c5f6802e141b3008d6960c83c4cf407c0a1effa271ef62ac90c1` |

The existing host helper creates `.ack` before writing the digest. The source's close hook can observe that file and read it before the write completes. The recorded equality is consistent with that race. The transient file contents were unavailable after teardown. The separate host adapter writes and flushes an exclusive sibling before hard-linking it to `.ack` and removes the sibling in `finally`. Review found that the first exploratory adapter's root-owned `0600` file would prevent the protected service UID from reading it. The second revision keeps the sibling `0600` while writing and explicitly sets `0644` once the content is complete, before publishing it inside the existing isolated vault. It keeps any previously published acknowledgement intact. The exact candidate, trusted service code, and historical evidence remain unchanged. Bounded tests exercise full visibility and the final mode at publication, collision with a prior acknowledgement, and malformed or competing writes. Native execution of the corrected host adapter remains pending. [Existing host protocol](../../environments/v2/tenantcloud/native/observe.py) · [Role-readable adapter](../../qualification/v2/tenantcloud_atomic_observer_ack_rev2.py) · [Bounded tests](../../tests/v2/test_tenantcloud_atomic_observer_ack.py)

Use the exact local WSL interpreter to reproduce a separately pinned host preflight. `run` is optional and requires the authorized native lane and a fresh role-specific output.

```bash
repo="$PWD"
cd /tmp
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$repo/src:$repo"
py="$repo/.local/native-harbor/bin/python"
tool=qualification.v2.tenantcloud_atomic_observer_ack_rev2
scratch="$repo/.local/v2"
task="$scratch/standalone/tenantcloud-analyst-prior-membership-v21-01/tenantcloud-report-governance-v2"
original="$scratch/tenantcloud-analyst-prior-membership-v21-01-pin.json"
plan="$scratch/tenantcloud-analyst-prior-atomic-ack-host-02-pin.json"

if [[ ! -e "$plan" ]]; then
    "$py" -B -m "$tool" stage "$task" "$original" "$plan"
fi
"$py" -B -m "$tool" check "$task" "$original" "$plan"

# Only for an authorized fresh diagnostic run.
"$py" -B -m "$tool" run "$task" "$original" "$plan" "$scratch/tenantcloud-analyst-prior-atomic-ack-native-01" nop
```
