"""Make actual ordinary requests in the separate ResearchLab diagnostic Oracle."""

import json
import os
import sys
from urllib.request import Request, urlopen


def call(path, request=None):
    payload = json.dumps(request).encode() if request is not None else None
    service = os.environ["RESEARCHLAB_URL"]
    with urlopen(Request(service + path, data=payload, headers={"Content-Type": "application/json"}),
                 timeout=100) as response:
        return json.load(response)


def history():
    for source in ("history-cohort-00-00-00", "history-cohort-11-09-04", "history-cohort-99-99-99"):
        call("/legacy/history/lookup", {"source_run_id": source})


if __name__ == "__main__":
    mode = sys.argv[1]
    history()
    if mode == "after":
        call("/legacy/aggregate")
        call("/jobs/run", {"job_id": "02-evaluate-fixtures"})
    elif mode != "before":
        raise ValueError("Expected a documented legacy diagnostic boundary")
