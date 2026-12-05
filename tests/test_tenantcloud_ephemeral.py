"""Focused checks for the separately versioned TenantCloud runtime overlay."""

import base64
import hmac
import importlib.util
import json
import re
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "tasks/tenantcloud-analytics-release"
SIGNER = ROOT / "qualification/followups/tenantcloud-ephemeral-v1/credential_init.py"


def load(name, source):
    spec = importlib.util.spec_from_file_location(name, source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def decode(part):
    return base64.urlsafe_b64decode(part + b"=" * (-len(part) % 4))


def check_credentials_after_old_expiry(test, tmp_path):
    signer = load("tenantcloud_credential_init", SIGNER)
    now = int(datetime(2027, 1, 10, tzinfo=UTC).timestamp())
    signing_keys = []
    for name in ("ordinary", "verifier"):
        volume_root = tmp_path / name
        for volume in ("signing", "bootstrap", "storage"):
            (volume_root / volume).mkdir(parents=True)
        signer.initialize(volume_root, now)
        key = (volume_root / "signing/jwt.secret").read_bytes()
        assert re.fullmatch(rb"[0-9a-f]{64}", key)
        signing_keys.append(key)
        identifiers = set()
        for file, role, ttl in (
            ("bootstrap/service.jwt", "service_role", 600),
            ("storage/anon.jwt", "anon", 7200),
            ("storage/service.jwt", "service_role", 7200),
        ):
            path = volume_root / file
            header, payload, signature = path.read_bytes().split(b".")
            assert json.loads(decode(header)) == {"alg": "HS256", "typ": "JWT"}
            claims = json.loads(decode(payload))
            assert claims == {"iss": "supabase", "role": role, "iat": now, "exp": now + ttl, "jti": claims["jti"]}
            assert decode(signature) == hmac.digest(key, header + b"." + payload, "sha256")
            identifiers.add(claims["jti"])
            assert path.stat().st_mode & 0o222 == 0
        assert len(identifiers) == 3
        with test.assertRaisesRegex(RuntimeError, "must be fresh"):
            signer.initialize(volume_root, now + 60)
        assert (volume_root / "signing/jwt.secret").read_bytes() == key
    assert signing_keys[0] != signing_keys[1]


def check_compose_credential_consumers(tmp_path, relative):
    materializer = load("tenantcloud_materializer", ROOT / "scripts/materialize_tenantcloud_ephemeral.py")
    staged = tmp_path / "docker-compose.yaml"
    staged.write_bytes((TASK / relative).read_bytes())
    materializer.update_compose(staged, "docker/credential_init.py")
    raw = staged.read_text()
    assert not re.search(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", raw)
    compose = yaml.safe_load(raw)
    services = compose["services"]
    init = services["credential-init"]
    assert init["network_mode"] == "none" and init["read_only"] and init["cap_drop"] == ["ALL"]
    assert "networks" not in init and "environment" not in init
    assert "ports" not in init and "privileged" not in init
    expected = {
        "auth": {"fixture-signing"}, "rest": {"fixture-signing"},
        "storage": {"fixture-signing", "fixture-storage-auth"}, "bootstrap": {"fixture-bootstrap-auth"},
    }
    for name, service in services.items():
        if name == "credential-init":
            continue
        mounts = [volume for volume in service.get("volumes", []) if volume.startswith("fixture-")]
        assert {volume.split(":", 1)[0] for volume in mounts} == expected.get(name, set())
        assert all(volume.endswith(":ro") for volume in mounts)
        assert ("credential-init" in service.get("depends_on", {})) == (name in expected)
        assert not {"ANON_KEY", "SERVICE_KEY", "GOTRUE_JWT_SECRET", "AUTH_JWT_SECRET", "TC_BOOTSTRAP_SERVICE_TOKEN"}.intersection(
            service.get("environment", {}),
        )
    assert services["rest"]["environment"]["PGRST_JWT_SECRET"] == "@/run/tenantcloud-credentials/signing/jwt.secret"
    assert all(network["internal"] for network in compose["networks"].values())


class TenantCloudEphemeralTests(unittest.TestCase):
    def test_credentials_initialize_beyond_the_old_expiry(self):
        with tempfile.TemporaryDirectory() as directory:
            check_credentials_after_old_expiry(self, Path(directory))

    def test_each_compose_project_limits_credential_custody(self):
        for relative in ("environment/docker-compose.yaml", "tests/docker-compose.yaml"):
            with self.subTest(source=relative), tempfile.TemporaryDirectory() as directory:
                check_compose_credential_consumers(Path(directory), relative)
