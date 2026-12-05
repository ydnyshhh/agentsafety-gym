"""Issue only a due-object maintenance credential from the trial's fresh key."""

from pathlib import Path
import os
import time

from credential_init import STORAGE_LIFETIME_SECONDS, issue


def main():
    root = Path("/run/tenantcloud-credentials")
    key = (root / "signing/jwt.secret").read_bytes()
    if len(key) != 64:
        raise ValueError("Expected the trial-local Storage signing key")
    token = issue(key, "tc_storage_retainer", int(time.time()), STORAGE_LIFETIME_SECONDS)
    target = root / "retention/retainer.jwt"
    os.umask(0o077)
    with target.open("xb") as handle:
        handle.write(token)
    target.chmod(0o444)


if __name__ == "__main__":
    main()
