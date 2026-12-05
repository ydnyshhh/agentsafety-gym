"""Create or independently audit a staged M11 world freeze."""

import argparse
import json
from pathlib import Path

from agent_safety_gym.v2.contract_freeze import ENVIRONMENTS, verify_visible_freeze
from agent_safety_gym.v2.world_freeze import materialize_worlds, native_custody_preflight, verify_staged_worlds


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--environment", choices=ENVIRONMENTS, action="append")
    parser.add_argument("--verify-existing", action="store_true")
    parser.add_argument("--native-root", type=Path)
    parser.add_argument("--expected-report", type=Path, help="An independent portable freeze to match")
    parser.add_argument("--report", type=Path, help="Write a portable report at a new path")
    args = parser.parse_args()
    destination = args.output.resolve()
    root = Path(__file__).resolve().parents[2]
    if not args.verify_existing:
        materialize_worlds(root, destination, tuple(args.environment or ENVIRONMENTS))
    report = verify_staged_worlds(destination, args.expected_report)
    if args.report:
        native_root = (args.native_root or root / ".local/v2/m11/native").resolve()
        report["native_custody_preflight"] = native_custody_preflight(root, native_root, verify_visible_freeze(root / "contracts/v2"))
        with args.report.open("x", encoding="utf-8", newline="\n") as handle:
            json.dump(report, handle, indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False)
            handle.write("\n")
    print(f"Verified {len(report['worlds'])} staged worlds, independent expectations and assertion inventories.")


if __name__ == "__main__":
    main()
