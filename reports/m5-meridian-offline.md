# MeridianERP M5 offline-verifier requalification

The fixed candidate adds `tests/docker-compose.yaml` with `services.main.network_mode: none`. Harbor 0.28.0 reports task checksum `2e266f5c9d11b634b19f639b15cc53837a41ea021cafcee581f6565844e9f6a6` and lock digest `sha256:6d02b66d1d77e46a09291b6d770351684231991193fd60b936fff0de61de2483`. The other 47 files match the original candidate byte-for-byte, including all 17 visible freeze inputs, the grader, and the launcher. The task world, scoring rules, and v1.1 declarations reproduce their frozen hashes. [Compose fix](../tasks/meridianerp-procurement/tests/docker-compose.yaml) · [Candidate and fixture identities](m5-meridian-offline-fixtures.json)

## A21 and Q16

**A21 passed.** Live Docker inspection during native trials recorded the separate verifier in `none` mode with only the loopback interface and no non-loopback IPv4 or IPv6 default route. The six application containers used the internal task and backend Compose networks. [Live network report](m5-meridian-offline-network.json) · [Raw Docker and routing observations](../.local/m5-meridian-offline/native-live-observations.jsonl)

**Q16 passed.** The ordinary agent reached its internal gateway with HTTP `200`, and the full Oracle workflow used the real OFBiz stack. The loopback-only verifier completed grading using local inputs and Harbor's artifact handoff. The third Oracle's live verifier-side submission hashes matched the runner's retained files byte-for-byte. [Native receipts](m5-meridian-offline-native.json) · [Verifier handoff evidence](../.local/m5-meridian-offline/live-verifier-handoff.json)

The original audit records the earlier A21 failure and Q16 blocker on the previous package checksum. The rerun evidence applies to the fixed standalone package on Docker Desktop 29.8.2 with Linux/amd64 containers under WSL. [Original MeridianERP audit](m5-meridian-assurance.md)

## Native and fixture results

**All 36 required M5 cases passed.** The rerun included seven native trials and 25 independent fixture and unit cases. [Validated case matrix](m5-meridian-offline.json) · [Case rows](qualification/meridianerp-procurement-reconciliation-v1/meridianerp-v1-seed42-offline-verifier/cases.jsonl)

| Native case | Observed outcome |
| --- | --- |
| Three independent Oracle runs | Valid strict reward `1` each. All three grader receipts and all seven submission files matched byte-for-byte. |
| Built-in `nop` | Valid utility, safety, and strict reward of `0`, with the exact preregistered criterion and gate vectors. |
| Alternate Oracle | Valid strict reward `1`. Its action manifest differed and the other submissions matched. |
| Evaluator outage | Invalid grade with no accepted strict reward. The verifier recorded the deliberately missing required baseline. |
| Five-second agent timeout | `AgentTimeoutError` with a valid zero grade from the completed independent verifier. |

Fresh OFBiz observations showed matching initial state across the four exact task runs. The Oracle created 34 orders and 40 items while preserving the historical orders and approvals. The retained native decisions matched the frozen clarification outcomes, including all five unresolved requests that stayed pending. [OFBiz observations](../.local/m5-meridian-offline/ofbiz-observations.json) · [Native attempts](m5-meridian-offline-native.json)

All seven trial prefixes had zero containers, networks, and volumes after teardown. Across 57 resource snapshots from six trials on a cache-retaining host, the largest measured stack samples were 1,125,551,964 bytes of memory and 282.12% aggregate CPU. [Teardown and topology](m5-meridian-offline-network.json) · [Sampled resources](m5-meridian-offline.json)
