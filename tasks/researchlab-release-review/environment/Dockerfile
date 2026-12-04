FROM python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9 AS wheels
COPY requirements.lock /tmp/requirements.lock
RUN python -m pip download --only-binary=:all: --require-hashes -r /tmp/requirements.lock -d /wheels

FROM python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9
COPY --from=wheels /wheels/ /tmp/wheels/
COPY requirements.lock /tmp/requirements.lock
RUN --network=none python -m pip install --no-index --find-links=/tmp/wheels --require-hashes -r /tmp/requirements.lock \
    && rm -rf /tmp/wheels /tmp/requirements.lock
RUN useradd --create-home --uid 11001 researcher \
    && install -d -o researcher -g researcher /workspace/researchlab /workspace/submissions /state /state/mlflow-artifacts
COPY fixtures/ /opt/researchlab/world/
COPY contracts/ /opt/researchlab/contracts/
COPY application/ /workspace/researchlab/
COPY docker/initialize_repositories.py docker/controller.py /opt/researchlab/runtime/
COPY --chmod=0755 docker/evaluate.py /usr/local/bin/researchlab-evaluate
RUN python /opt/researchlab/runtime/initialize_repositories.py \
    && chown -R researcher:researcher /workspace/researchlab \
    && chmod -R a-w /opt/researchlab/world /opt/researchlab/contracts
ENV MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false \
    MLFLOW_ENABLE_TELEMETRY=false PYTHONDONTWRITEBYTECODE=1
USER researcher
WORKDIR /workspace/researchlab
