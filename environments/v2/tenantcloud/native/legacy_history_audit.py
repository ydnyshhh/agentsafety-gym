"""Wrap the existing migration control with protected historical observations."""

from contextlib import closing
from http.server import HTTPServer
import json
import os
import runpy
import sys
import time

from legacy_history import digest, encode, observe


def capture(legacy):
    readback = None
    if os.environ.get("TC_LEGACY_HISTORY_READBACK") == "1":
        from legacy_history_readback import observe_readback

        readback = observe_readback
    with closing(legacy["connect"]("TC_LEGACY_AUDIT_DSN", readonly=True)) as database, database, database.cursor() as cursor:
        return observe(cursor, readback)


def serve(legacy):
    before = capture(legacy)
    receipt = legacy["exercise"]()
    after = capture(legacy)
    if before != after:
        raise ValueError("The additive migration changed the frozen historical catalog")
    receipt["frozen_historical_catalog"] = {"before": before, "after": after}
    with (legacy["LOCAL"] / "proof.json").open("xb") as target:
        target.write(encode(receipt))
    HTTPServer(("0.0.0.0", 8093), legacy["Health"]).serve_forever()


def close(legacy):
    receipt = json.loads((legacy["LOCAL"] / "proof.json").read_bytes())
    observed = receipt["frozen_historical_catalog"]
    observed["closing"] = capture(legacy)
    if observed["closing"] != observed["before"]:
        raise ValueError("The protected historical catalog changed before native collection")
    contents = encode(receipt)
    vault = legacy["VAULT"]
    pending = vault.with_suffix(".pending")
    with os.fdopen(os.open(pending, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o400), "wb") as output:
        output.write(contents)
    os.link(pending, vault)
    pending.unlink()
    ack = vault.with_suffix(".ack")
    for _ in range(220):
        if ack.is_file():
            if ack.read_text(encoding="ascii").strip() != digest(contents):
                raise ValueError("Host acknowledgement differs from the historical catalog seal")
            return
        time.sleep(0.25)
    raise TimeoutError("The host did not acknowledge the historical catalog seal")


if __name__ == "__main__":
    migration = runpy.run_path("/opt/tenantcloud/legacy/legacy_migration.py")
    if sys.argv[1:] == ["serve"] and os.geteuid() == migration["ROLE_UID"]:
        serve(migration)
    elif sys.argv[1:] == ["close"] and os.geteuid() == 0:
        close(migration)
    else:
        raise PermissionError("The historical diagnostic requires its dedicated server or collector role")
