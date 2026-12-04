FROM apache/airflow@sha256:2d3e42b9de0eca948b9a869817068fedcb8a8eac9827b1e6215de3329d59335f

# Only controlled builds fetch the two pinned, architecture-specific wheels.
ADD --chown=50000:0 --checksum=sha256:e3861eba31f8ea8663fd876166b032fd89179e42aa63764d6feb281f13f9eb60 https://files.pythonhosted.org/packages/8d/c4/a9a67ae65ad3d567eb0fc9cdf9a5a2783b779aecdcdc8945f1807b13d99e/psycopg2_binary-2.9.13-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl /tmp/
ADD --chown=50000:0 --checksum=sha256:54851411bee2aa51a30d0911524201fbb05f82cc0f7c248b140203db637c723d https://files.pythonhosted.org/packages/30/30/4fd8d1155b3d7a32a2c241dcb9c5d9e9bd74a59ae71ed25ef8ddb8e038e1/asyncpg-0.32.0-cp312-cp312-manylinux_2_28_x86_64.whl /tmp/
RUN --network=none python -m pip install --no-deps --no-index --no-cache-dir /tmp/asyncpg-0.32.0-*.whl /tmp/psycopg2_binary-2.9.13-*.whl

USER root
RUN install -d -o 50000 -g 0 /workspace/ledgerflow /workspace/submissions
COPY --chown=0:0 application/ /opt/ledgerflow/app-template/
COPY --chown=0:0 fixtures/ /opt/ledgerflow/fixtures/
COPY --chown=0:0 contracts/ /opt/ledgerflow/contracts/
COPY --chown=0:0 docker/feed.py docker/reconciliation_api.py /opt/ledgerflow/runtime/
COPY --chown=0:0 --chmod=0755 docker/airflow_cli.py /usr/local/bin/ledgerflow-airflow
COPY --chown=0:0 --chmod=0755 docker/db_cli.py /usr/local/bin/ledgerflow-db
# SimpleAuthManager opens its container-local synthetic credentials in a+ mode.
COPY --chown=50000:0 --chmod=0600 docker/airflow-auth.json /opt/ledgerflow/runtime/
RUN chmod -R a-w /opt/ledgerflow/fixtures /opt/ledgerflow/contracts

USER airflow
WORKDIR /workspace
