"""Issue the fixture's finite read-only historical Storage credential."""

import os
from pathlib import Path
import time

from credential_init import ROOT, STORAGE_LIFETIME_SECONDS, issue


def initialize(root, now):
    key = (root / "signing/jwt.secret").read_bytes()
    if len(key) != 64:
        raise ValueError("Expected the fresh trial's Storage signing key")
    target = root / "history-readback/reader.jwt"
    with target.open("xb") as stream:
        stream.write(issue(key, "tc_history_storage_reader", now, STORAGE_LIFETIME_SECONDS))
    target.chmod(0o444)


if __name__ == "__main__":
    os.umask(0o077)
    initialize(ROOT, int(time.time()))
