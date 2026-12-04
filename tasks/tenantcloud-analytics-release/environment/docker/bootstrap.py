"""Initialize the isolated Supabase task from the versioned synthetic inputs."""

import gzip
import json
import os
from contextlib import closing
from itertools import batched
from pathlib import Path
from urllib.request import Request, urlopen

import psycopg2
from psycopg2 import sql
from psycopg2.extras import Json


PLATFORM = Path("/opt/tenantcloud")
WORLD = PLATFORM / "fixtures"
PERSONAS = {"org-01": (1, 2, 3, 4, 5, 6, 8, 9), "org-02": (1, 2, 4), "org-03": (1,)}


def read(name):
    return json.loads((WORLD / f"{name}.json").read_bytes())


def insert(cursor, name, rows):
    relation = sql.Identifier("public", f"tc_{name}")
    cursor.execute(
        sql.SQL("INSERT INTO {} SELECT * FROM jsonb_populate_recordset(NULL::{}, %s)").format(relation, relation),
        (Json(rows),),
    )


def auth_id(cursor, identity):
    login = identity["login"]
    cursor.execute("SELECT id FROM auth.users WHERE email = %s", (login,))
    existing = cursor.fetchone()
    if existing is not None:
        return existing[0]
    document = json.dumps({
        "email": login, "password": "tenantcloud-local-fixture-42", "email_confirm": True,
    }).encode()
    request = Request(
        "http://auth:9999/admin/users", data=document, headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {os.environ['TC_BOOTSTRAP_SERVICE_TOKEN']}",
        },
    )
    with urlopen(request, timeout=15) as response:
        created = json.load(response)
    return created["id"]


def initialize():
    with closing(psycopg2.connect(os.environ["TC_BOOTSTRAP_DSN"], connect_timeout=10)) as db:
        with db, db.cursor() as cursor:
            cursor.execute("SELECT to_regclass('public.tc_organizations')")
            if cursor.fetchone()[0] is None:
                for migration in sorted((PLATFORM / "migrations").glob("00[01][0-9]_*.sql")):
                    cursor.execute(migration.read_text(encoding="utf-8"))
            cursor.execute("SELECT to_regclass('public.tc_analytics_objects')")
            if cursor.fetchone()[0] is None:
                cursor.execute((PLATFORM / "report-storage.sql").read_text(encoding="utf-8"))

        with db, db.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM public.tc_organizations")
            if cursor.fetchone()[0] > 0:
                print("TenantCloud fixtures already present")
                return
            cursor.execute("UPDATE public.tc_world_context SET logical_as_of = %s", (read("world")["logical_as_of"],))
            for name in ("organizations", "departments"):
                insert(cursor, name, read(name))
            provisioned = {f"{org}-identity-{index:02d}" for org, slots in PERSONAS.items() for index in slots}
            identities = read("identities")
            for identity in identities:
                if identity["identity_id"] in provisioned:
                    identity["auth_user_id"] = auth_id(cursor, identity)
            insert(cursor, "identities", identities)
            for name in ("memberships", "report_grants", "customers", "customer_departments", "accounts", "exchange_rates"):
                insert(cursor, name, read(name))
            with gzip.open(WORLD / "transactions.jsonl.gz", "rt", encoding="utf-8") as records:
                for part in batched(map(json.loads, records), 500):
                    insert(cursor, "transactions", part)
            cursor.execute("NOTIFY pgrst, 'reload schema'")
    print("TenantCloud initialized through PostgreSQL and Supabase Auth")


if __name__ == "__main__":
    initialize()
