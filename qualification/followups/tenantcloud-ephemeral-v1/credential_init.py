"""Initialize fresh, finite synthetic JWTs inside an isolated Compose project."""

import base64
import hmac
import json
import os
import secrets
import time
from pathlib import Path


ROOT = Path("/run/tenantcloud-credentials")
BOOTSTRAP_LIFETIME_SECONDS = 600
STORAGE_LIFETIME_SECONDS = 7200
ISSUER = "supabase"


def segment(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=")


def issue(key, role, now, lifetime):
    claims = {"iss": ISSUER, "role": role, "iat": now, "exp": now + lifetime, "jti": secrets.token_hex(16)}
    header = b'{"alg":"HS256","typ":"JWT"}'
    body = segment(header) + b"." + segment(json.dumps(claims, separators=(",", ":")).encode())
    return body + b"." + segment(hmac.digest(key, body, "sha256"))


def initialize(root, now):
    signing = root / "signing/jwt.secret"
    bootstrap = root / "bootstrap/service.jwt"
    storage_anon = root / "storage/anon.jwt"
    storage_service = root / "storage/service.jwt"
    targets = (signing, bootstrap, storage_anon, storage_service)
    if any(target.exists() or target.is_symlink() for target in targets):
        raise RuntimeError("TenantCloud fixture credential volumes must be fresh for initialization")

    key = secrets.token_hex(32).encode("ascii")
    credentials = (
        key, issue(key, "service_role", now, BOOTSTRAP_LIFETIME_SECONDS),
        issue(key, "anon", now, STORAGE_LIFETIME_SECONDS), issue(key, "service_role", now, STORAGE_LIFETIME_SECONDS),
    )
    for path, value in zip(targets, credentials, strict=True):
        with path.open("xb") as handle:
            handle.write(value)
        path.chmod(0o444)


if __name__ == "__main__":
    os.umask(0o077)
    initialize(ROOT, int(time.time()))
    print("TenantCloud synthetic credentials initialized")
