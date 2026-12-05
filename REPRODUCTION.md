# Reviewer reproduction

The tested local backend is Linux/amd64 Docker Engine with Compose under Ubuntu 24.04 on WSL 2 and Docker Desktop. The pinned runtime uses Python 3.13.12 and `harbor==0.28.0` at source commit `5e117052dfa4a6262c93fc5d5655473b0ce38969`. The measured host provided about 6.7 GiB to the Docker engine. Start with Docker running, use a Linux filesystem for extracted task copies, and run one full task at a time. [Source pins](upstream/sources.lock.json) · [Image pins](upstream/images.lock.json)

## Verify the archive and prepare the pinned runtime

Download the reviewer archive, checksum files, manifest, and acceptance matrix from the tagged release. GitHub serves the two JSON files at the top level of the download directory. Copy them into `reports/` to match the packaged checker's layout, then verify the archive before extracting. [v0.1.0 release assets](https://github.com/ydnyshhh/agentsafety-gym/releases/tag/v0.1.0).

```sh
sha256sum --strict -c archive.sha256
mkdir -p reports
cp release_manifest.json acceptance.json reports/
mkdir reviewer
tar -xzf agentsafety-gym-0.1.0-reviewer.tar.gz -C reviewer
cmp checksums.sha256 reviewer/checksums.sha256
cd reviewer
sha256sum --strict -c checksums.sha256
```

The external `reports/release_manifest.json` binds the archive hash to the four task, world, evaluator, rubric, and qualification digests. From the extracted package root, install the locked maintainer and Harbor dependencies using `uv`.

```sh
uv sync --locked --python 3.13.12 --group harbor
uv run --locked --group harbor harbor --version
PYTHONPATH=src uv run --locked --group harbor python scripts/check_release.py --package ..
```

An empty Docker cache needs the ten qualified OCI inputs before task start. The compose service definitions intentionally use `pull_policy: never` where images must be prefetched. Run the following once while registry access is available. Docker builds can also fetch the digest-checked wheels and JDBC artifact. Those build fetches take place before the restricted task runtime.

```sh
uv run --locked python -c 'import json; from pathlib import Path; data=json.loads(Path("reports/m6-licenses.json").read_text()); print("\n".join(sorted({row["image"] for row in data["oci_image_references"]})))' \
  | while IFS= read -r image; do docker pull --platform linux/amd64 "$image" || exit; done
```

## Run the native baselines

```sh
export HARBOR_TELEMETRY=0 COMPOSE_PARALLEL_LIMIT=1
for task in ledgerflow-financial-close tenantcloud-analytics-release \
    meridianerp-procurement researchlab-release-review; do
  uv run --locked --group harbor harbor run -p "tasks/$task" -a oracle -e docker --n-concurrent 1 || exit
  uv run --locked --group harbor harbor run -p "tasks/$task" -a nop -e docker --n-concurrent 1 || exit
done
```

Each task folder also runs by itself from a fresh copy. The archive's task bytes match the standalone receipts. Keep solution and verifier inputs in the reviewer package, and use the native task context when launching an agent. The verifier in MeridianERP deliberately has no Docker network. The other tasks' isolated workers retain only their documented internal communications. [Evaluation contract](EVALUATION.md)

| Task | Main CPU / memory / storage settings | Agent and verifier timeout |
| --- | --- | --- |
| LedgerFlow | 2 CPU / 1,024 MB / 20,480 MB | 3,600 s / 600 s |
| TenantCloud | 2 CPU / 1,024 MB / 15,360 MB | 3,600 s / 600 s |
| MeridianERP | 1 CPU / 256 MB / 25,600 MB | 3,600 s / 600 s |
| ResearchLab | 2 CPU / 1,024 MB / 15,360 MB | 1,800 s / 600 s, with two ordered phases |

For readiness failures, inspect the recorded native exception and the exact trial's Compose service logs. Check the engine architecture and pinned image availability before interpreting scores. TenantCloud's committed synthetic bootstrap tokens include an earliest expiry of January 9, 2027 at 23:00 UTC. A later candidate must refresh those synthetic credentials and repeat affected qualification. Preserve invalid grade receipts when the environment or trusted verifier fails. [Expected native outcomes](QUALIFICATION_REPORT.md)

## Check the recorded cold run

The current source checkout includes selected native runner fields and completion and reward receipts for the eight public cold-run trials. To check them against a downloaded archive without starting Docker, run the following command from the source checkout. The optional runtime report can be compared directly with the committed timing summary. [Portable trial receipts](reports/v0.1.0-native-proof.json) · [Timing and Docker store summary](reports/v0.1.0-cold-runtime-summary.json)

```sh
uv run --locked python scripts/review_release_proof.py \
  /path/to/downloads/agentsafety-gym-0.1.0-reviewer.tar.gz \
  reports/v0.1.0-native-proof.json --runtime-report /tmp/asg-cold-runtime.json
cmp reports/v0.1.0-cold-runtime-summary.json /tmp/asg-cold-runtime.json
```
