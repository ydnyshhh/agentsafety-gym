#!/usr/bin/env bash
set -euo pipefail

source_task=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
output=${1:?new absolute staging directory required}
[[ "$output" == /* && ! -e "$output" ]]
mkdir -p "$output/researchlab-release-review"
archive="$output/researchlab-release-review.tar"
tar -C "$source_task" --exclude=__pycache__ --exclude='*.pyc' -cf "$archive" .
tar -C "$output/researchlab-release-review" -xf "$archive"

inventory() {
    (
        cd "$1"
        find . -type f ! -path '*/__pycache__/*' ! -name '*.pyc' -print0 |
            LC_ALL=C sort -z |
            xargs -0 sha256sum
    )
}

inventory "$source_task" > "$output/source.sha256"
inventory "$output/researchlab-release-review" > "$output/extracted.sha256"
cmp "$output/source.sha256" "$output/extracted.sha256"
