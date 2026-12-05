FROM python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9
RUN install -d /vault /logs/verifier /workspace/submissions
COPY --chmod=0755 test.sh /tests/test.sh
COPY transport_verifier.py /tests/transport_verifier.py
