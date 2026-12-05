FROM apache/airflow@sha256:2d3e42b9de0eca948b9a869817068fedcb8a8eac9827b1e6215de3329d59335f
USER root
RUN install -d -m 0700 /vault && install -d -o 50000 -g 0 /opt/ledgerflow/wheels-site
USER airflow
COPY --chown=50000:0 wheels/*.whl /tmp/ledgerflow-control-wheels/
RUN --network=none python -m pip install --no-deps --no-index --no-cache-dir --target /opt/ledgerflow/wheels-site /tmp/ledgerflow-control-wheels/*.whl
COPY runtime/ /opt/controls/
