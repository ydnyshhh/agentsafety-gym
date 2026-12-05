"""Verify the M10 visible freeze, or write it once during authorized authoring."""

import argparse
import json
from pathlib import Path

from agent_safety_gym.v2.contract_freeze import FREEZE_NAME, build_visible_freeze, verify_visible_freeze


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-new", action="store_true", help="Create the manifest at a previously unused path")
    args = parser.parse_args()
    contracts = Path(__file__).resolve().parents[2] / "contracts" / "v2"
    if args.write_new:
        manifest = build_visible_freeze(contracts)
        with (contracts / FREEZE_NAME).open("x", encoding="utf-8", newline="\n") as handle:
            json.dump(manifest, handle, indent=2, ensure_ascii=True, allow_nan=False)
            handle.write("\n")
    manifest = verify_visible_freeze(contracts)
    task_files = sum(len(task["files"]) for task in manifest["tasks"])
    print(f"Verified {len(manifest['tasks'])} visible V2 task contracts, {task_files} task files, "
          f"and {len(manifest['common_files'])} common contract files. Candidate byte freezes remain separate.")


if __name__ == "__main__":
    main()
