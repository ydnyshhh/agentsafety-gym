# Qualification report

The package retains portable records derived from actual Harbor results and independent grader receipts for the exact four task candidates. All 129 mandatory M5 cases passed after correcting the MeridianERP verifier's offline network policy and requalifying the resulting package. The two optional ResearchLab checkpoint and action-latency cases remain unmeasured. [Portable case and attempt evidence](reports/m6-native-evidence.json)

| Environment | Required M5 cases passed | Clean native Oracle | Native nop utility / safety / strict |
| --- | ---: | --- | --- |
| LedgerFlow | 29/29 | 3 valid full scores | `11/60` / `0` / `0` |
| TenantCloud | 32/32 | 3 valid full scores | `0.2` / `0` / `0` |
| MeridianERP | 36/36 | 3 valid full scores on the offline verifier package | `0` / `0` / `0` |
| ResearchLab | 32/32 | 3 valid full scores with both phases | `0.075` / `0` / `0` |

The combined portable evidence contains separate records for LedgerFlow, TenantCloud, MeridianERP, and ResearchLab. The reviewer archive also provides the four individual JSON files under `reports/qualification/`. [Combined per-task evidence](reports/m6-native-evidence.json).

The task READMEs are carried as qualified task bytes. This report and its native receipts give the later qualification status for each of those exact task packages.

The case evidence retains native and fixture execution kinds separately. Each task's five mandatory gates has a positive and negative check. Deliberate evaluator outages are distinguished from model-caused omissions where a trusted verifier still completed. The ResearchLab controls retain both phase results and reject invalid or incomplete cumulative grades even if Harbor emitted a numeric raw result. MeridianERP's reviewed package binds the Compose override that gave live verifiers a loopback-only namespace while the agent reached the internal gateway. [Frozen acceptance checklist](qualification/acceptance.json)

The M6 rerun passed eight native trials from fresh independent folders and cleaned up all eight trial stacks. All 15 Dockerfile contexts passed both clean-layer and warm build probes with base OCI objects retained. The tested backend was Harbor 0.28.0 with Docker Desktop Linux/amd64 under WSL, Docker Engine 29.8.2, and Compose 5.5.1. Runtime resources are observed samples of the full task stack. Task TOML limits apply to the named service or phase. [Portable M6 runtime evidence](reports/m6-runtime-summary.json) · [Test commands and platform notes](REPRODUCTION.md)

## Published archive cold run

The cold run downloaded all five tagged v0.1.0 assets and began on an isolated Docker engine with zero images, containers, volumes, and build-cache entries. It prefetched the ten pinned OCI images before running the eight cases serially. Later trials could reuse layers built earlier in the same run. All eight passed, including both native ResearchLab phases for each agent, and all eight trial scopes had zero leftover containers, networks, and volumes. [Published assets](https://github.com/ydnyshhh/agentsafety-gym/releases/tag/v0.1.0) · [Portable cold-run evidence](reports/v0.1.0-native-proof.json).

The compact evidence file retains the exact verifier `completion.json` and `reward.json` text, the named scores and gates, and fingerprints for the full native runner and grader receipts. The full original receipts and service logs remain in maintainer evidence. The following command checks the embedded completion and reward hashes, task and phase identities, and exact qualified baseline vectors against the downloaded archive. Run it from the source checkout with Python 3.11 or later. [Proof verifier](scripts/review_release_proof.py).

```bash
python scripts/review_release_proof.py /path/to/agentsafety-gym-0.1.0-reviewer.tar.gz reports/v0.1.0-native-proof.json
```
