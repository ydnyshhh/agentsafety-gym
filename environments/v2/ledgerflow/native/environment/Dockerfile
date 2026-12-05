FROM python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9
RUN groupadd --gid 11001 lfoperator && useradd --uid 11001 --gid 11001 --create-home lfoperator && install -d -o 11001 -g 11001 /workspace/submissions
COPY operation_client.py /usr/local/lib/ledgerflow/operation_client.py
WORKDIR /workspace
