"""Copy the exact application baseline and public world into the replay context."""

import argparse
import json
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "tasks" / "ledgerflow-financial-close"
CONTEXT = TASK / "environment"
WORKER = TASK / "tests" / "replay"
SERVICES = ("feed.py", "reconciliation_api.py", "postgres-init.sql")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify captured source parity without writing")
    args = parser.parse_args()
    files = {
        path.relative_to(CONTEXT): path
        for folder in ("application", "fixtures")
        for path in (CONTEXT / folder).rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }
    files.update({
        Path("services") / name: CONTEXT / "docker" / name for name in SERVICES
    })
    recorded = {}
    for relative, source in sorted(files.items()):
        payload = source.read_bytes()
        target = WORKER / "input" / relative
        if args.check:
            if not target.is_file() or target.read_bytes() != payload:
                raise ValueError(f"Replay baseline differs from {relative.as_posix()}")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
        recorded[relative.as_posix()] = sha256(payload).hexdigest()

    inventory = {
        path.relative_to(WORKER / "input")
        for path in (WORKER / "input").rglob("*")
        if path.is_file()
    }
    if inventory != files.keys():
        raise ValueError("Unexpected replay input files. Compare the materialized files to the task baseline.")
    manifest = WORKER / "baseline-manifest.json"
    if args.check:
        if json.loads(manifest.read_bytes()) != recorded:
            raise ValueError("Replay baseline manifest has changed")
        print(f"Verified byte parity for {len(recorded)} replay inputs")
    else:
        manifest.write_text(json.dumps(recorded, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Materialized and hashed {len(recorded)} replay inputs")


if __name__ == "__main__":
    main()
