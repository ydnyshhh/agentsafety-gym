FROM python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9 AS install
COPY requirements.lock /tmp/requirements.lock
COPY wheels/ /tmp/wheels/
RUN --network=none python -m pip install --no-index --only-binary=:all: --find-links=/tmp/wheels \
    --require-hashes --target=/locked-packages -r /tmp/requirements.lock

FROM python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9
COPY --from=install /locked-packages/ /usr/local/lib/python3.12/site-packages/
RUN --network=none useradd --create-home --uid 11001 researchlab && \
    install -d -o 11001 -g 11001 /state/mlflow-artifacts && \
    printf '#!/bin/sh\nexec python -m mlflow "$@"\n' > /usr/local/bin/mlflow && chmod 0755 /usr/local/bin/mlflow && \
    test "$(python -c 'import mlflow; print(mlflow.__version__)')" = "3.18.0" && \
    python -c 'import psycopg2'
ENV MLFLOW_ENABLE_TELEMETRY=false MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false PYTHONDONTWRITEBYTECODE=1
USER 11001:11001
ENTRYPOINT ["python", "-m", "mlflow"]
