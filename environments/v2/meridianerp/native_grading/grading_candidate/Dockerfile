FROM python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9
RUN --network=none install -d -m 0755 /workspace /logs/verifier /run/meridian-verifier-inbox /tests
COPY bundle/ /opt/meridian-grader/
COPY --chmod=0444 entrypoint.py /tests/entrypoint.py
COPY --chmod=0755 test.sh /tests/test.sh
RUN --network=none python -I -S -B /tests/entrypoint.py --check-bundle /opt/meridian-grader
WORKDIR /workspace
