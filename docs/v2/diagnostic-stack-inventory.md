# V2 diagnostic stack inventory

The inventory binds four diagnostic task trees to the installed Harbor and Docker identity report, then joins separate retained original, replay, and bounded-regression receipts to their exact staged task locks. It records evidence for V2-A05 and V2-A07 at diagnostic scope. Final acceptance still requires the selected release candidates and their own qualification. [Runtime identity](../../reports/v2/continuation-qualified-runtime-identity.json) · [Machine-readable inventory](../../reports/v2/diagnostic-stack-inventory.json)

| Runtime-identity diagnostic | Ordinary Compose definitions | Separate verifier definitions | Directly observed workflow |
| --- | ---: | --- | --- |
| LedgerFlow normalization | 13 | 1 | Native Airflow recorded 48 stages per normalization mode and 12 untouched rejections. The separate admitted-validation lock recorded 12 valid attempts over 24 stages. |
| TenantCloud owner profile | 17 | 2 | Original and source-adopted replay produced scoped report and CSV evidence, owner-profile revision, and protected authorization, storage, billing, and retention witnesses. |
| MeridianERP grader pair | 7 | 1 | Native Oracle and nop used OFBiz, durable PostgreSQL, protected receipts, independent fresh replay and the separate verifier. A distinct lock witnessed transaction rollback and same-key recovery. |
| ResearchLab R9 | 11 | 3 per phase | Native Harbor retained the two phase boundaries. The separately captured graph observed 11 service roles, seven completed jobs and seven MLflow runs, with ordinary review and historical PostgreSQL and MLflow evidence. |

One Compose service definition is one declared name within a specific YAML file. Setup roles and transport peers count in their own scopes. The inventory includes declared image references, pinned Dockerfile base images, dependency conditions and profile counts. The graph’s retained topology directly witnesses service-role presence. The operation receipts support the named module-to-behavior links. Replicas and simultaneous container residency require separate runtime measurements.

File counts and byte totals cover regular files within each exact staged task. Each category binds a sorted path-to-hash map. Files count wherever staged, so copies in separate areas each contribute to the relevant category. Authored environment code, reference solutions, and verifier or replay code have separate categories. Compose, Dockerfiles, contracts and materialization metadata share a category. Upstream image contents, source LOC and code coverage are outside the measurement scope. [Scope and attribution](../../qualification/v2/diagnostic_stack_inventory_scope.py) · [Counting implementation](../../qualification/v2/diagnostic_stack_inventory.py)

| Runtime-identity diagnostic | Staged files | Authored environment code | Authored verification and replay | Fixtures and retained inputs | Upstream vendor and packaged dependencies |
| --- | ---: | ---: | ---: | ---: | --- |
| LedgerFlow | 257 | 31 | 3 | 204 | 2 binary dependencies |
| TenantCloud | 99 | 23 | 3 | 31 | 8 vendor files and 1 binary dependency |
| MeridianERP | 223 | 8 | 20 | 20 | 1 binary dependency and 151 bundled verifier dependency files |
| ResearchLab | 93 | 17 | 15 | 21 | Upstream runtime supplied through pinned images and dependency locks |

The regression cross-check ran 38 tests across the four module maps. Three focused inventory tests covered category attribution, Compose definitions and dependency accounting, and rejection of a mismatched native lock or result hash.

The reader uses retained `.local/v2` task and trial files plus portable receipts and runs offline with the project’s installed Harbor environment. From the WSL repository root, write a fresh reproduction and compare it byte for byte.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
.local/native-harbor/bin/python -B -m qualification.v2.diagnostic_stack_inventory \
  --output .local/v2/reproduced-diagnostic-stack-inventory.json
cmp reports/v2/diagnostic-stack-inventory.json .local/v2/reproduced-diagnostic-stack-inventory.json
.local/native-harbor/bin/python -B -m unittest discover -s tests/v2 -p test_diagnostic_stack_inventory.py
```
