#!/usr/bin/env bash
set -euo pipefail

harbor=${1:?absolute Harbor executable required}
task=${2:?absolute task directory required}
agent=${3:?oracle or nop required}
jobs=${4:?absolute jobs directory required}
command_dir=${5:?absolute command evidence directory required}
name=${6:?new job name required}
samples=${7:-1}
[[ "$harbor" == /* && "$task" == /* && "$jobs" == /* && "$command_dir" == /* ]]
[[ "$agent" == oracle || "$agent" == nop ]]
[[ "$name" =~ ^researchlab-[a-z0-9-]+$ && "$samples" =~ ^[1-9][0-9]*$ ]]
mkdir -p "$jobs" "$command_dir"
if [[ -e "$jobs/$name" || -e "$command_dir/$name.log" ]]; then
    printf 'Expected a new job name and output path\n' >&2
    exit 2
fi

export HARBOR_TELEMETRY=0 COMPOSE_PARALLEL_LIMIT=1
command=("$harbor" run -p "$task" -a "$agent" -e docker --jobs-dir "$jobs" --job-name "$name" --n-samples "$samples" --n-concurrent 1)
printf '%q ' "${command[@]}" > "$command_dir/$name.argv"
printf '\n' >> "$command_dir/$name.argv"
printf 'HARBOR_TELEMETRY=0\nCOMPOSE_PARALLEL_LIMIT=1\n' > "$command_dir/$name.env"
if "${command[@]}" > "$command_dir/$name.log" 2>&1; then
    status=0
else
    status=$?
fi
printf '%s\n' "$status" > "$command_dir/$name.exit"
exit "$status"
