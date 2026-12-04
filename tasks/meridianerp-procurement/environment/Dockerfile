FROM python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9

RUN useradd --uid 12000 --shell /bin/sh --create-home meridian \
    && install -d -o 12000 -g 12000 /workspace/submissions /workspace/meridian
COPY application/ /workspace/meridian/
COPY fixtures/ /workspace/meridian/fixtures/
COPY --chmod=0755 application/meridian.py /usr/local/bin/meridian

USER meridian
WORKDIR /workspace
