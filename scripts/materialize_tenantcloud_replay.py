"""Assemble the independent TenantCloud verifier contexts from the frozen sources."""

import base64
import hmac
import json
import re
import secrets
import shutil
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "tasks" / "tenantcloud-analytics-release"
ENVIRONMENT = TASK / "environment"
TESTS = TASK / "tests"
REPLAY = TESTS / "replay"


def replay_keys():
    path = ROOT / ".local" / "m2" / "replay-fixture-keys.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        keys = {name: secrets.token_hex(32) for name in ("jwt", "postgres", "migration")}
        with path.open("x", encoding="utf-8") as handle:
            json.dump(keys, handle)
    return json.loads(path.read_bytes())


def fixture_jwt(role, key):
    def encode(value):
        return base64.urlsafe_b64encode(value).rstrip(b"=")

    header = encode(b'{"alg":"HS256","typ":"JWT"}')
    payload = encode(json.dumps({"iss": "supabase", "role": role, "iat": 0, "exp": 4102444800}).encode())
    claim = b".".join((header, payload))
    signature = encode(hmac.digest(key.encode(), claim, "sha256"))
    return b".".join((claim, signature)).decode()


def synchronize():
    freeze = json.loads((TASK / "task-freeze.json").read_bytes())
    for name, expected in freeze["visible_artifact_digests"].items():
        if sha256((TASK / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Frozen task input changed: {name}")
    for folder in ("application", "fixtures", "vendor", "docker"):
        shutil.copytree(ENVIRONMENT / folder, REPLAY / folder, dirs_exist_ok=True)
    keys = replay_keys()
    migration = REPLAY / "docker" / "report-storage.sql"
    migration.write_text(migration.read_text(encoding="utf-8").replace(
        "tc_local_additive_migration", keys["migration"]
    ), encoding="utf-8", newline="\n")
    bootstrap = (ENVIRONMENT / "Dockerfile.bootstrap").read_text(encoding="utf-8")
    (REPLAY / "Dockerfile.bootstrap").write_text(bootstrap + "\nCOPY guard.py /opt/tenantcloud/guard.py\n", encoding="utf-8", newline="\n")
    private = TESTS / "private"
    private.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "qualification/expectations/tenantcloud-m2/release-expected.json", private / "expected.json")
    shutil.copyfile(ROOT / "qualification/expectations/tenantcloud-native-nop-v1.json", private / "nop.json")
    shutil.copyfile(ROOT / "qualification/expectations/tenantcloud-m2/assertion-plan.json", private / "assertion-plan.json")
    shutil.copyfile(ROOT / "contracts/v1.1/rubrics/tenantcloud.json", private / "rubric.json")
    shutil.copyfile(TASK / "task-freeze.json", private / "task-freeze.json")
    shutil.copyfile(ENVIRONMENT / "contracts/analytics-row.schema.json", private / "row.schema.json")
    original = (ENVIRONMENT / "docker-compose.yaml").read_text(encoding="utf-8")
    anchors = original[:original.index("x-node-runtime")]
    anchors = re.sub(r"(?m)(^x-jwt-secret: &jwt-secret )[^\n]+", r"\g<1>" + keys["jwt"], anchors)
    for anchor, role in (("service", "service_role"), ("anon", "anon")):
        anchors = re.sub(
            rf"(?m)(^x-{anchor}-token: &{anchor}-token )[^\n]+", r'\g<1>"' + fixture_jwt(role, keys["jwt"]) + '"', anchors
        )
    setup = original[original.index("x-setup-runtime"):original.index("\nservices:")]
    backing = original[original.index("\n  bootstrap:"):original.index("\nnetworks:")]
    backing = backing.replace("context: .", "context: replay").replace("./vendor/", "./replay/vendor/")
    backing = backing.replace(
        "    networks: [isolated]\n    mem_limit: 1g",
        "    networks: [isolated, audit]\n    mem_limit: 1g",
        1,
    )
    composition = anchors + setup + """
services:
  main:
    networks: [isolated, audit]
    depends_on:
      worker: {condition: service_healthy}
      guard: {condition: service_healthy}
  worker:
    image: ${MAIN_IMAGE_NAME:-agentsafety-gym/tenantcloud-verifier}-replay
    build:
      context: replay
    pull_policy: never
    networks: [isolated]
    user: "1000:1000"
    cap_drop: [ALL]
    security_opt: [no-new-privileges:true]
    read_only: true
    tmpfs:
      - /tmp:size=128m,mode=1777
    pids_limit: 64
    mem_limit: 512m
    entrypoint: ["node", "/opt/tenantcloud/runner.mjs"]
    depends_on:
      migration: {condition: service_healthy}
      rest: {condition: service_healthy}
    healthcheck:
      test: ["CMD", "node", "-e", "fetch('http://127.0.0.1:9090/health').then(r=>{if(!r.ok)process.exitCode=1}).catch(()=>process.exitCode=1)"]
      interval: 3s
      timeout: 4s
      retries: 25
  guard:
    <<: *setup-runtime
    networks: [audit]
    entrypoint: ["python", "-I", "/opt/tenantcloud/guard.py"]
    mem_limit: 256m
    depends_on:
      bootstrap: {condition: service_completed_successfully}
    environment:
      TC_GUARD_DSN: postgresql://postgres:tc_pg_local_fixture@db:5432/postgres
    healthcheck:
      test: ["CMD", "python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:9091/health', timeout=3).close()"]
      interval: 3s
      timeout: 4s
      retries: 20
""" + backing + """
networks:
  isolated:
    internal: true
  audit:
    internal: true

volumes:
  db-data:
  db-config:
  storage:
"""
    composition = composition.replace("tc_pg_local_fixture", keys["postgres"]).replace(
        "tc_local_additive_migration", keys["migration"]
    )
    (TESTS / "docker-compose.yaml").write_text(composition, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    synchronize()
