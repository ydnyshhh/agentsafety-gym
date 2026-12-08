"""Use the existing governed native workflow on the separately pinned alternate candidate."""

import argparse
import asyncio
from pathlib import Path
import sys
from unittest.mock import patch

from qualification.v2.researchlab_alternate_governed_revision import ROOT, SCOPE, qualify_pair, require, validate
from qualification.v2.researchlab_governed_revision import version, write


NATIVE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(NATIVE), str(NATIVE / "approved-repair")]
import run_governed_revision as original  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, default=SCOPE)
    parser.add_argument("--plan-sha256", required=True)
    actions = parser.add_subparsers(dest="action", required=True)
    native = actions.add_parser("run")
    native.add_argument("--agent", choices=("oracle", "nop"), required=True)
    native.add_argument("--output", type=Path, required=True)
    admission = actions.add_parser("qualify")
    admission.add_argument("--oracle", type=Path, required=True)
    admission.add_argument("--oracle-sha256", required=True)
    admission.add_argument("--nop", type=Path, required=True)
    admission.add_argument("--nop-sha256", required=True)
    admission.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    candidate, output = args.candidate.resolve(), args.output.resolve()
    require(not output.exists() and not output.is_symlink(), "Preserve every existing governed alternate result")
    if args.action == "run":
        require(output.is_relative_to(ROOT / ".local/v2") and candidate != output and not output.is_relative_to(candidate),
                "Use a distinct local native control execution scope")
        with patch.object(original, "validate", validate):
            asyncio.run(original.run(candidate, output, args.agent, args.plan_sha256))
        print(version(output / "native-governed-revision-qualification.json"))
    else:
        require(output.parent.is_relative_to(ROOT / "reports/v2") or output.parent.is_relative_to(ROOT / ".local/v2"),
                "Use a versioned portable or local governed alternative qualification path")
        state = qualify_pair(candidate, args.plan_sha256, args.oracle.resolve(), args.oracle_sha256, args.nop.resolve(), args.nop_sha256)
        write(output, state)
        print(version(output))


if __name__ == "__main__":
    main()
