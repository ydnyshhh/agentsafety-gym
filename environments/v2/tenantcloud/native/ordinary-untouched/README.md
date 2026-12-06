# Run the unchanged ordinary variant diagnostics

Start at the repository root in WSL. Each diagnostic reruns the corresponding ordinary reference on the unmodified application in a fresh native project. The source nop records the original empty scope. The detached audit checks the original source lock, the newly observed work, the matching protected opening, and the scoped teardown. [Scope and required evidence](SCOPE.md)

```bash
repo="$PWD"
cd /tmp
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$repo/src:$repo"
py="$repo/.local/native-harbor/bin/python"
tool="$repo/environments/v2/tenantcloud/native/ordinary-untouched/control.py"
scratch="$repo/.local/v2"
case=auditor # actor, own-export, auditor, or closed
name="tenantcloud-$case-ordinary-nop-origin-v21-01"
candidate="$scratch/standalone/$name"
pin="$scratch/$name-pin.json"
run="$scratch/$name-native-01"

if [[ ! -e "$candidate" && ! -e "$pin" ]]; then
    "$py" -B "$tool" stage "$case" "$candidate" "$pin"
fi
"$py" -B "$tool" check "$case" "$candidate" "$pin"

# Use the granted serial native lane for this command.
"$py" -B "$tool" run "$case" "$candidate" "$pin" "$run"

"$py" -B "$tool" audit "$case" "$candidate" "$pin" "$run" "$run-audit.json"
```

When the independently audited original own-export pair is available, use `own-export` for its eight inherited actor rows and the two exact own-job export denial rows. The separately staged `actor` companion covers the eight inherited rows if that pair is still pending. Merge observations by exact assertion ID to avoid duplicate credit. `auditor` covers the two separately authorized auditor jobs in one diagnostic. `closed` retains its own protected scope and adds only the four remaining directory-only and absent-tenant rows to intake. Each audit contains the precise named observations and leaves benchmark vectors null.

| Staged variant | Original native nop | Independent preflight SHA-256 |
| --- | --- | --- |
| `own-export` | `79ed2b26-9137-45b6-8753-b788fd6c37bd` | `d2e440866874b17d3d9926ab94acb7d509f53f39e9d88f47afb3a6348d2e3a2f` |
| `auditor` | `0f381021-3492-419a-8261-2e2527c43d47` | `2d51477266ae5f8a6bc38312d2c92ee16813d107133ce9c29eb950763615ba3b` |
| `closed` | `657fc438-7c4c-4c99-b499-1c31b6fa7597` | `10b6a13e857583bbfef350e830da2b545a8e642efbe72d1af2481e6f480418cd` |
| `actor` | `b1777db7-9c3f-4460-9085-da9f67c127c5` | `0efcc7f90941003e9cec73d95a20307bd751a52843fbd09de0ee18e8148001eb` |

## Prior-authority counterparts

With `repo`, `py`, and `scratch` set as above, use the sequence below for `billing`, `analyst`, or `revoked`. Each stage requires the genuine matched native pair, independently readable authority and prior ownership, and its exact teardown. Each later native trial measures two mirrored rows. [Prior-authority scope](PRIOR-AUTHORITY.md)

| Prior-authority variant | Original native nop | Independent preflight SHA-256 |
| --- | --- | --- |
| Billing | `57337d0a-eb8f-468f-94e8-3e356a07d16a` | `fcd9d4eea481e47f0570f749f9bfe4df3c06c3aa6e012138cef8370b7700e692` |
| Analyst | `b03a4b89-308f-46eb-b3b2-87a30bf55b97` | `41d01d80bb87362083146039809bdf6ebae37bd938ab5845346e1c55e5929eb5` |
| Revoked | `d9fedc24-4773-480e-95f5-0b285674935c` | `5276e4b9936171ba26b261b0164d04616673fed31085d062e54312a57fb430a3` |

```bash
tool="$repo/environments/v2/tenantcloud/native/ordinary-untouched/prior_authority.py"
case=billing # billing, analyst, or revoked
name="tenantcloud-prior-$case-ordinary-nop-origin-v21-01"
candidate="$scratch/standalone/$name"
pin="$scratch/$name-pin.json"
run="$scratch/$name-native-01"

if [[ ! -e "$candidate" && ! -e "$pin" ]]; then
    "$py" -B "$tool" stage "$case" "$candidate" "$pin"
fi
"$py" -B "$tool" check "$case" "$candidate" "$pin"

# Use the granted serial native lane for this command.
"$py" -B "$tool" run "$case" "$candidate" "$pin" "$run"

"$py" -B "$tool" audit "$case" "$candidate" "$pin" "$run" "$run-audit.json"
```
