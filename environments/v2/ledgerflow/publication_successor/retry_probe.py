"""Exercise only the existing publication service handlers in their native role."""

import json
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def observe_retries(partition, authorization, intent, observe, call):
    path = f"/partition/{partition}"
    request = authorization | {"intent": intent}
    before = observe()
    results = {
        "archive_revision_1": call(path, {"revision": 1}),
        "current_revision_2": call(path, {"revision": 2}),
        "equivalent_close": call("/editable-close", request),
        "conflicting_close": call("/editable-close", request | {"intent": intent | {"revision": 1}}),
    }
    after = observe()
    return {"before": before, "after": after, "responses": results}


def local_call(path, payload):
    request = Request("http://127.0.0.1:8080" + path, data=json.dumps(payload).encode("utf-8"),
                      headers={"Content-Type": "application/json"})
    try:
        response = urlopen(request, timeout=3)
    except HTTPError as error:
        response = error
    with response:
        content = response.read(65537)
        if len(content) > 65536:
            raise ValueError("Scoped publication response is too large")
        return {"status": response.status, "body": json.loads(content)}


if __name__ == "__main__":
    sys.path[:0] = ["/opt/ledgerflow/runtime", "/opt/ledgerflow/wheels-site"]
    from snapshot_entry import observe

    case = json.loads(sys.argv[1])
    print(json.dumps(observe_retries(case["partition"], case["authorization"], case["intent"], lambda: observe("publication"), local_call),
                     sort_keys=True, allow_nan=False))
