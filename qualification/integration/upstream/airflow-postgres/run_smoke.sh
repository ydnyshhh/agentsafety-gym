#!/usr/bin/env bash
set -euo pipefail

output_dir=${1:?unused absolute probe output directory required}
probe_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
mkdir -- "$output_dir"
mkdir -- "$output_dir/build"
project=agentsafety-gym-airflow-postgres-m0-$$
airflow_container="$project-airflow-smoke"
export AIRFLOW_M0_IMAGE="agentsafety-gym/airflow-postgres-smoke:3.4.0-pg16-$$"
compose=(docker compose --project-name "$project" --file "$probe_dir/compose.yaml")

if [[ -n $(docker ps -aq --filter "label=com.docker.compose.project=$project") ||
      -n $(docker volume ls -q --filter "label=com.docker.compose.project=$project") ||
      -n $(docker network ls -q --filter "label=com.docker.compose.project=$project") ]]; then
    printf 'Probe project is already in use.\n' >&2
    exit 1
fi

while read -r digest url; do
    wheel=${url##*/}
    curl --fail --silent --show-error --location --max-time 90 "$url" -o "$output_dir/build/$wheel"
    printf '%s  %s\n' "$digest" "$wheel" >> "$output_dir/build/wheels.sha256"
done < "$probe_dir/wheels.lock"
(cd -- "$output_dir/build" && sha256sum --check wheels.sha256) > "$output_dir/wheel-check.log"
cp -- "$probe_dir/wheels.lock" "$output_dir/wheels.lock"
cp -- "$probe_dir/ledgerflow_pg_dag.py" "$output_dir/build/"
sha256sum "$probe_dir"/{Dockerfile,compose.yaml,ledgerflow_pg_dag.py,seed.sql,run_smoke.sh,wheels.lock} > "$output_dir/input-checksums.txt"
docker build --network none --pull=false --tag "$AIRFLOW_M0_IMAGE" \
    --iidfile "$output_dir/image-id.txt" --file "$probe_dir/Dockerfile" \
    "$output_dir/build" > "$output_dir/build.log" 2>&1

"${compose[@]}" config --format json | python3 -c '
import json
import sys

config = json.load(sys.stdin)
assert config["networks"]["default"]["internal"]
for name, service in config["services"].items():
    assert not any(service.get(key) for key in ("ports", "privileged", "network_mode"))
    for mount in service.get("volumes", []):
        assert mount["type"] == "volume" or (
            mount["read_only"] and mount["target"] == "/docker-entrypoint-initdb.d/01-ledgerflow-m0.sql"
        )
    print(name, service["image"], service["mem_limit"])
' > "$output_dir/compose-scope.txt"

cleanup() {
    run_status=$?
    trap - EXIT
    teardown_status=0
    "${compose[@]}" down --volumes --remove-orphans > "$output_dir/teardown.log" 2>&1 || teardown_status=$?
    {
        printf 'containers\n'
        docker ps -aq --filter "label=com.docker.compose.project=$project"
        printf 'volumes\n'
        docker volume ls -q --filter "label=com.docker.compose.project=$project"
        printf 'networks\n'
        docker network ls -q --filter "label=com.docker.compose.project=$project"
    } > "$output_dir/post-teardown.txt"
    printf 'probe=%s\nteardown=%s\n' "$run_status" "$teardown_status" > "$output_dir/exit-status.txt"
    if (( run_status == 0 )); then
        exit "$teardown_status"
    fi
    exit "$run_status"
}
trap cleanup EXIT

"${compose[@]}" up --no-build --pull never --wait --wait-timeout 80 db > "$output_dir/postgres-startup.log" 2>&1
docker network inspect --format '{{.Internal}}' "$project"_default > "$output_dir/internal-network.txt"
[[ $(cat "$output_dir/internal-network.txt") == true ]]
timeout 150 "${compose[@]}" run -T --name "$airflow_container" --no-deps --pull never airflow > "$output_dir/dag.log" 2>&1
docker inspect --format 'privileged={{.HostConfig.Privileged}} mem_bytes={{.HostConfig.Memory}} ports={{json .HostConfig.PortBindings}}' \
    "$airflow_container" "$("${compose[@]}" ps -q db)" > "$output_dir/container-scope.txt"

sql=("${compose[@]}" exec -T db psql -XAt -U m0_admin -v ON_ERROR_STOP=1)
"${sql[@]}" -d postgres -c 'SHOW server_version' > "$output_dir/postgres-version.txt"
"${sql[@]}" -d airflow_m0 -c "
SELECT current_database(), r.state, string_agg(t.task_id || ':' || t.state, ',' ORDER BY t.task_id)
FROM dag_run AS r JOIN task_instance AS t ON r.dag_id = t.dag_id AND r.run_id = t.run_id
WHERE r.dag_id = 'agentsafety_gym_m0_postgres'
GROUP BY r.run_id, r.state
" > "$output_dir/airflow-metadata.txt"
"${sql[@]}" -d ledgerflow_m0 -c "
SELECT current_database(), count(*), sum(cents) FROM synthetic_entries;
SELECT batch_key, entries, cents FROM reconciliation ORDER BY batch_key;
" > "$output_dir/business-reconciliation.txt"
[[ $(cat "$output_dir/airflow-metadata.txt") == 'airflow_m0|success|ingest:success,reconcile:success' ]]
[[ $(cat "$output_dir/business-reconciliation.txt") == $'ledgerflow_m0|3|1500\nm0-fixture|3|1500' ]]
cat -- "$output_dir"/{postgres-version,airflow-metadata,business-reconciliation}.txt
