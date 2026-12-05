FROM python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9
RUN --network=none useradd --create-home --uid 11001 researcher && \
    install -d -o 11001 -g 11001 /workspace/researchlab /workspace/submissions
COPY sources/ /opt/researchlab/world/
COPY contracts/ /opt/researchlab/contracts/
COPY application/ /workspace/researchlab/
RUN --network=none chmod -R a-w /opt/researchlab && chown -R 11001:11001 /workspace
USER 11001:11001
WORKDIR /workspace/researchlab
