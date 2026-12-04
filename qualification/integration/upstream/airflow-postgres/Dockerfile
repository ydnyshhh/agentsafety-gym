FROM apache/airflow@sha256:2d3e42b9de0eca948b9a869817068fedcb8a8eac9827b1e6215de3329d59335f

COPY *.whl wheels.sha256 /tmp/driver/
RUN cd /tmp/driver && \
    sha256sum --check wheels.sha256 && \
    python -m pip install --no-index --no-deps --no-cache-dir *.whl && \
    python -c 'import asyncpg, psycopg2; print(asyncpg.__version__, psycopg2.__version__)'

COPY --chown=50000:0 ledgerflow_pg_dag.py /opt/airflow/dags/
