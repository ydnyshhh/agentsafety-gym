FROM python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9
WORKDIR /workspace/researchlab
RUN mkdir -p /workspace/submissions /state /logs/verifier /logs/artifacts
COPY --chmod=0755 test.sh /tests/test.sh
COPY grade.py narrative.py /tests/
COPY private/ /tests/private/
