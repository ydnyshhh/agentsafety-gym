"""Publish complete host acknowledgements readable by the existing TenantCloud service roles."""

import argparse
from pathlib import Path
from unittest.mock import patch

from qualification.v2 import tenantcloud_atomic_observer_ack as original
from qualification.v2.tenantcloud_ordinary_scope_named import read, ref, require


_STOCK_PREFLIGHT = original.expected
_FLUSH = "        stream.flush()\n"
require(original.ATOMIC_ACK.count(_FLUSH) == 1, "The exact retained atomic ACK protocol changed")
ATOMIC_ACK = original.ATOMIC_ACK.replace(_FLUSH, _FLUSH + "        os.fchmod(stream.fileno(), 0o644)\n", 1)


def expected(candidate, original_pin):
    return _STOCK_PREFLIGHT(candidate, original_pin) | {"format": "tenantcloud-host-atomic-ack-diagnostic-v2",
        "host_adapter": ref(Path(__file__).resolve()), "retained_atomic_host_base": ref(Path(original.__file__).resolve()),
        "pending_mode": "0600", "published_mode": "0644"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("stage", "check", "run"):
        cli = commands.add_parser(action)
        for path in ("candidate", "original_pin", "plan", *(() if action != "run" else ("output",))):
            cli.add_argument(path, type=lambda value: Path(value).resolve())
        if action == "run":
            cli.add_argument("role", choices=("oracle", "nop"))
    args = vars(parser.parse_args())
    action = args.pop("action")
    if action == "check":
        plan = args.pop("plan")
        require(read(plan) == expected(**args), "The detached role-readable host protocol differs from its exact preflight")
    else:
        with patch.object(original, "expected", expected), patch.object(original, "ATOMIC_ACK", ATOMIC_ACK):
            {"stage": original.stage, "run": original.execute}[action](**args)
