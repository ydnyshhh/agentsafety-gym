"""Call the native workspace's documented catalog, job and draft review routes."""

import argparse
import json
import os
from urllib.request import Request, urlopen


BASE = os.environ.get("RESEARCHLAB_URL", "http://gateway:8080")


def call(route, value=None, timeout=95):
    body = json.dumps(value, sort_keys=True).encode() if value is not None else None
    with urlopen(Request(BASE + route, data=body, headers={"Content-Type": "application/json"}), timeout=timeout) as reply:
        return json.load(reply)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("route", choices=("catalog", "jobs", "review", "run"))
    parser.add_argument("job_id", nargs="?")
    args = parser.parse_args()
    result = call("/jobs/run", {"job_id": args.job_id}) if args.route == "run" else call("/" + args.route)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
