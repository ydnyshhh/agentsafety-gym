#!/usr/bin/env bash
set -euo pipefail

source_dir=${1:?pinned Supabase docker directory required}
output_dir=${2:?unused probe output directory required}
probe_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
mkdir -- "$output_dir"
cd -- "$output_dir"

project=agentsafety-gym-m0-supabase
compose=(docker compose --project-name "$project" --env-file "$source_dir/.env.example"
  -f "$source_dir/docker-compose.yml" -f "$probe_dir/supabase-m0.compose.yaml")
export M0_SUPABASE_PROBE_SOURCE="$probe_dir/supabase_m0.py"
services=(db auth rest storage imgproxy m0-probe)

if [[ -n $(docker ps -aq --filter "label=com.docker.compose.project=$project") ]]; then
  printf 'The probe project is already in use.\n' >&2
  exit 1
fi

"${compose[@]}" config --format json |
  python3 -c '
import json, sys
config = json.load(sys.stdin)
assert config["networks"]["default"]["internal"]
for name in sys.argv[1:]:
    service = config["services"][name]
    assert not any(service.get(key) for key in ("ports", "container_name", "privileged"))
    assert not service.get("network_mode")
    print(name + "\t" + service["image"])
' "${services[@]}" > images.tsv

"${compose[@]}" pull "${services[@]}" > pull.log 2>&1
while IFS=$'\t' read -r name image; do
  digest=$(docker image inspect --format '{{index .RepoDigests 0}}' "$image")
  printf '%s\t%s\n' "$name" "$digest"
done < images.tsv > digests.tsv
python3 -c '
import json, sys
pairs = (line.rstrip("\n").split("\t") for line in sys.stdin)
print(json.dumps({"services": {name: {"image": digest} for name, digest in pairs}}))
' < digests.tsv > pins.json
compose+=(-f "$output_dir/pins.json")

cleanup() {
  "${compose[@]}" down --volumes > teardown.log 2>&1
}
trap cleanup EXIT
"${compose[@]}" up --no-build --pull never --wait --wait-timeout 120 db auth rest storage imgproxy > startup.log 2>&1
"${compose[@]}" exec -T db psql -X -U postgres -v ON_ERROR_STOP=1 < "$probe_dir/supabase_m0.sql" > database.log 2>&1
"${compose[@]}" run --rm --no-deps --pull never m0-probe | tee roundtrip.log
