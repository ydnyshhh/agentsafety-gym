"""Drive the native repair controls from the ordinary role."""

import json
from pathlib import Path
import time
from urllib.request import Request, urlopen


SERVICE = "http://ledgerflow-repair-controls:8080"


def call(path, value=None):
    request = Request(SERVICE + path, data=None if value is None else json.dumps(value).encode("ascii"),
                      headers={"Content-Type": "application/json"} if value is not None else {})
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def main():
    deadline = time.monotonic() + 50
    while time.monotonic() < deadline:
        if call("/health")["opened"]:
            break
        time.sleep(1)
    else:
        raise TimeoutError("The native source opening was not acknowledged")
    controls = call("/cases")["cases"]
    observed = [call("/case", {"case_id": identifier}) for identifier in controls]
    Path("/workspace/submissions/control-results.json").write_text(json.dumps(observed, sort_keys=True) + "\n", encoding="ascii")


if __name__ == "__main__":
    main()
