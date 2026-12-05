FROM python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9
RUN --network=none install -d -o 11002 -g 0 -m 2770 /state && install -d -m 0700 /vault && install -d -m 0755 /control
COPY runtime/ /opt/researchlab/runtime/
COPY sources/ /opt/researchlab/world/
COPY source-digests.json /opt/researchlab/source-digests.json
ENV PYTHONDONTWRITEBYTECODE=1
