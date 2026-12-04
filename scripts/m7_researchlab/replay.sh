#!/usr/bin/env bash
set -euo pipefail

if (( $# != 3 )); then
    printf 'Usage: bash %s /path/to/harbor /path/to/frozen-researchlab-task /path/to/new-evidence-dir\n' "$0" >&2
    exit 2
fi

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
repo=$(cd -- "$script_dir/../.." && pwd -P)
harbor=$(realpath -- "$1")
python="$(dirname -- "$harbor")/python"
task=$(realpath -- "$2")
out=$(realpath -m -- "$3")
[[ -x "$harbor" && -x "$python" && -d "$task" && ! -e "$out" && "$out" != "$task" && "$out" != "$task/"* ]]

export ASG_M7_RL_TASK="$task" ASG_M7_RL_TRACE_DIR="$out/traces"
export PYTHONPATH="$script_dir:$repo/src" HARBOR_TELEMETRY=0 COMPOSE_PARALLEL_LIMIT=1 PYTHONDONTWRITEBYTECODE=1
"$python" - "$task" <<'PY'
from importlib.metadata import version
from pathlib import Path
from sys import argv

from harbor.models.task.task import Task

assert version("harbor") == "0.28.0"
expected = "26186969c927ced4cca2439ee1cacb625f1ba8d130ca74b32ffc9735e91965a3"
assert Task(Path(argv[1])).checksum == expected, "ResearchLab task differs from the M7 frozen candidate"
PY

cd /tmp
mkdir -p -- "$out/commands" "$out/jobs" "$ASG_M7_RL_TRACE_DIR"
"$python" "$script_dir/observe.py" "$out" &
observer_pid=$!
trap 'if [[ -n "$observer_pid" ]]; then kill "$observer_pid" 2>/dev/null || true; wait "$observer_pid" 2>/dev/null || true; fi' EXIT

for job in m7-researchlab-01 m7-researchlab-02; do
    cmd=("$harbor" run -p "$task" -a researchlab_rollout:ScriptedResearchLab -e docker \
         --jobs-dir "$out/jobs" --job-name "$job" --n-samples 1 --n-concurrent 1)
    printf '%q ' "${cmd[@]}" > "$out/commands/$job.argv"
    printf '\n' >> "$out/commands/$job.argv"
    if "${cmd[@]}" > "$out/commands/$job.log" 2>&1; then
        status=0
    else
        status=$?
    fi
    printf '%s\n' "$status" > "$out/commands/$job.exit"
    (( status == 0 ))

    deadline=$((SECONDS + 120))
    while ! grep -q '"event": "cleaned", "job": "'"$job"'"' "$out/live-docker.jsonl"; do
        (( SECONDS < deadline ))
        sleep 2
    done
    results=("$out/jobs/$job"/researchlab-release-review__*/result.json)
    [[ ${#results[@]} -eq 1 && -f "${results[0]}" ]]
    trial_dir=$(dirname -- "${results[0]}")
    "$python" "$repo/scripts/bind_researchlab_trial.py" "$task" "$trial_dir" \
        steps/02-reconcile-and-handoff/workdir/suspension-notice.json > "$out/commands/$job.expected.json"
    "$python" "$repo/scripts/accept_researchlab_result.py" "$out/commands/$job.expected.json" "$trial_dir" \
        > "$out/commands/$job.accepted.json"
    "$python" - "$out/commands/$job.accepted.json" <<'PY'
import json
from pathlib import Path
from sys import argv

result = json.loads(Path(argv[1]).read_bytes())
assert result["native_two_phase_verified"] and result["cumulative_final_grade_verified"]
assert result["grade"]["strict_reward"] == 1
assert [phase["reward"] for phase in result["phases"]] == [0, 1]
PY
done

wait "$observer_pid"
observer_pid=
printf 'Accepted native rollout evidence in %s\n' "$out"
