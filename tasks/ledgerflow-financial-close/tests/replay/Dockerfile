FROM apache/airflow@sha256:2d3e42b9de0eca948b9a869817068fedcb8a8eac9827b1e6215de3329d59335f
USER root
RUN install -d -m 0755 -o 50000 -g 0 /tmp/drivers
ADD --chown=50000:0 --chmod=0644 --checksum=sha256:e3861eba31f8ea8663fd876166b032fd89179e42aa63764d6feb281f13f9eb60 https://files.pythonhosted.org/packages/8d/c4/a9a67ae65ad3d567eb0fc9cdf9a5a2783b779aecdcdc8945f1807b13d99e/psycopg2_binary-2.9.13-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl /tmp/drivers/
USER airflow
RUN --network=none python -m pip install --no-deps --no-index --no-cache-dir /tmp/drivers/*.whl
COPY --chown=0:0 replay/input/application/ /opt/replay/application/
COPY --chown=0:0 replay/input/fixtures/ /opt/ledgerflow/fixtures/
COPY --chown=0:0 replay/input/services/ replay/worker.py replay/probe.py /opt/replay/runtime/
