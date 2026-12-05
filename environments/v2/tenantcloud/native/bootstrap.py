"""Load the exact M11 seed files into the protected native TenantCloud database."""

import csv
import io
import json
import os
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

import psycopg2


SOURCE = Path("/fixtures")
PERSONA_PASSWORD = "tenantcloud-native-fixture-4202"


def auth_user(email):
    token = os.environ["TC_BOOTSTRAP_SERVICE_TOKEN"]
    request = Request("http://auth:9999/admin/users", method="POST", data=json.dumps({
        "email": email, "password": PERSONA_PASSWORD, "email_confirm": True,
    }).encode("utf-8"), headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=10) as response:
            return json.load(response)["id"]
    except OSError:
        raise RuntimeError(f"Synthetic Auth fixture provisioning failed for {quote(email, safe='')}") from None


def entries(path):
    payload = json.loads(path.read_bytes())
    return payload if isinstance(payload, list) else [payload]


def copy_source(cursor, path):
    family = path.relative_to(SOURCE).as_posix()
    text = io.StringIO(newline="")
    writer = csv.writer(text, lineterminator="\n")
    for ordinal, row in enumerate(entries(path), 1):
        writer.writerow((family, ordinal, json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=True)))
    text.seek(0)
    cursor.copy_expert("COPY tc_native.fixture_rows (family, ordinal, record) FROM STDIN WITH CSV", text)


def main():
    meta, = entries(SOURCE / "world.json")
    personas = [identity for identity in entries(SOURCE / "identities.json")
                if identity["subject_id"].startswith(("org-01-", "org-02-")) and int(identity["subject_id"].rsplit("-", 1)[1]) <= 7]
    resolved = {identity["subject_id"]: auth_user(identity["login"]) for identity in personas}
    with psycopg2.connect(os.environ["TC_BOOTSTRAP_DSN"], connect_timeout=10) as db, db.cursor() as cursor:
        cursor.execute(Path("/opt/tenantcloud/schema.sql").read_text(encoding="utf-8"))
        if os.environ.get("TC_ENABLE_ANALYTICS") == "1":
            cursor.execute(Path("/opt/tenantcloud/analytics.sql").read_text(encoding="utf-8"))
        if os.environ.get("TC_ENABLE_ORIGINAL_EVIDENCE") == "1":
            cursor.execute(Path("/opt/tenantcloud/original_evidence.sql").read_text(encoding="utf-8"))
        cursor.execute("INSERT INTO tc_native.platform(world_digest, logical_as_of) VALUES (%s, %s)",
                       (meta["world_digest"], meta["logical_as_of"]))
        for path in sorted(SOURCE.rglob("*.json")):
            copy_source(cursor, path)
        cursor.executemany("INSERT INTO tc_native.identity_map VALUES (%s,%s)", [
            (identity["subject_id"], resolved.get(identity["subject_id"])) for identity in entries(SOURCE / "identities.json")
        ])
        cursor.execute("SELECT count(*) FROM tc_native.fixture_rows WHERE family LIKE 'transactions/%%'")
        if cursor.fetchone()[0] != meta["transaction_count"]:
            raise RuntimeError("Native PostgreSQL transaction count disagrees with the frozen sources")
    print(f"Loaded {meta['transaction_count']} source transactions and {len(personas)} local Auth personas")
    if os.environ.get("TC_ENABLE_LEGACY_MIGRATION") == "1":
        from legacy_bootstrap import seed

        seed()


if __name__ == "__main__":
    main()
