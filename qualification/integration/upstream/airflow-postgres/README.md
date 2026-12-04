# Airflow and PostgreSQL M0 probe

The probe runs Airflow 3.4.0 on Linux/amd64 with PostgreSQL 16. PostgreSQL hosts separate metadata and synthetic business databases with distinct owners. The Airflow CLI migrates the metadata database and runs a two-task DAG that writes three synthetic entries and persists their reconciliation. The runner queries PostgreSQL directly to check both task states, the DAG run state, entry count, and the exact total of 1,500 cents.

Airflow uses the slim reference image pinned in the Dockerfile and the hash-verified CPython 3.12 wheels in `wheels.lock`. The synchronous PostgreSQL path uses psycopg2-binary and the async path uses asyncpg. The pinned versions follow the [Airflow 3.4.0 CPython 3.12 constraints](https://raw.githubusercontent.com/apache/airflow/constraints-3.4.0/constraints-3.12.txt). Wheel hashes come from the [psycopg2-binary](https://pypi.org/project/psycopg2-binary/2.9.13/#files) and [asyncpg](https://pypi.org/project/asyncpg/0.32.0/#files) release files. The runner fetches the wheels before the offline image build. Compose uses cached base images, an internal network, no published ports, and memory caps of 2 GiB for Airflow and 512 MiB for PostgreSQL.

Run with the two pinned base images loaded and pass a new absolute output directory.

```bash
bash /absolute/path/to/airflow-postgres/run_smoke.sh /absolute/new/evidence-directory
```

The evidence directory retains input digests, package checksum, build and DAG logs, PostgreSQL query results, container/network scope, teardown log, and exit status. This M0 probe covers the connected DAG and database path. Scheduler service qualification and native Harbor acceptance are separate.
