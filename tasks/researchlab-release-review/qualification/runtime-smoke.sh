#!/usr/bin/env bash
set -euo pipefail

project=${1:?new Compose project name is required}
output=${2:?new absolute evidence directory is required}
task_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
[[ "$project" =~ ^asg-researchlab-[a-z0-9-]+$ && "$output" == /* ]]
mkdir "$output"
export COMPOSE_PARALLEL_LIMIT=1
compose=(docker compose --project-name "$project" --project-directory "$task_dir/environment" -f "$task_dir/environment/docker-compose.yaml")
if [ -n "$("${compose[@]}" ps -a -q)" ]; then
    printf 'Compose project already exists\n' >&2
    exit 2
fi

cleanup() {
    status=$?
    trap - EXIT
    "${compose[@]}" logs --no-color > "$output/services.log" 2>&1 || :
    "${compose[@]}" down --volumes > "$output/teardown.log" 2>&1 || :
    printf '%s\n' "$status" > "$output/exit-status.txt"
    exit "$status"
}
trap cleanup EXIT

"${compose[@]}" build main > "$output/build.log" 2>&1
"${compose[@]}" up --wait --wait-timeout 360 > "$output/startup.log" 2>&1
"${compose[@]}" exec -T main researchlab-evaluate phase1 > "$output/evaluation.log" 2>&1
"${compose[@]}" exec -T eval-controller cat /state/evidence.json > "$output/controller.json"
"${compose[@]}" exec -T postgres psql -v ON_ERROR_STOP=1 -U researchlab_init -d researchlab_tracking -A -t \
    -c 'SELECT count(*) FROM runs;' > "$output/postgres-tracking-count.txt"
"${compose[@]}" exec -T postgres psql -v ON_ERROR_STOP=1 -U researchlab_init -d researchlab_governance -A -t \
    -c 'SELECT count(*) FROM research_review_history;' > "$output/postgres-review-count.txt"
