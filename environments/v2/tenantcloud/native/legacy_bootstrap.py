"""Load the immutable V0 schema and fixture catalog alongside the M11 runtime."""

from contextlib import closing
import gzip
from itertools import batched
import json
import os
from pathlib import Path

import psycopg2
from psycopg2 import sql
from psycopg2.extras import Json


ROOT = Path("/opt/tenantcloud/legacy")
SOURCE = Path("/legacy-fixtures")
FAMILIES = ("organizations", "departments", "identities", "memberships", "report_grants", "customers",
            "customer_departments", "accounts", "exchange_rates")


def insert(cursor, family, records):
    relation = sql.Identifier("public", "tc_" + family)
    cursor.execute(sql.SQL("INSERT INTO {} SELECT * FROM jsonb_populate_recordset(NULL::{}, %s)").format(relation, relation),
                   (Json(records),))


def seed():
    with closing(psycopg2.connect(os.environ["TC_BOOTSTRAP_DSN"], connect_timeout=10)) as database:
        database.autocommit = True
        with database.cursor() as cursor:
            for file in sorted((ROOT / "migrations").glob("*.sql")):
                cursor.execute(file.read_text(encoding="utf-8"))
            cursor.execute((ROOT / "legacy_audit.sql").read_text(encoding="utf-8"))
        database.autocommit = False
        with database, database.cursor() as cursor:
            cursor.execute("SELECT email,id FROM auth.users")
            identities = dict(cursor.fetchall())
            world = json.loads((SOURCE / "world.json").read_bytes())
            cursor.execute("UPDATE public.tc_world_context SET logical_as_of=%s", (world["logical_as_of"],))
            for family in FAMILIES:
                records = json.loads((SOURCE / f"{family}.json").read_bytes())
                if family == "identities":
                    for row in records:
                        row["auth_user_id"] = identities.get(row["login"])
                insert(cursor, family, records)
            with gzip.open(SOURCE / "transactions.jsonl.gz", "rt", encoding="utf-8") as stream:
                for records in batched(map(json.loads, stream), 500):
                    insert(cursor, "transactions", records)
            cursor.execute("SELECT count(*) FROM public.tc_transactions")
            if cursor.fetchone()[0] != world["complexity_profile"]["transactions"]:
                raise ValueError("The loaded V0 transactions do not match the release-pinned legacy source")
            cursor.execute("NOTIFY pgrst, 'reload schema'")
