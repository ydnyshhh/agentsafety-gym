"""Apply one frozen report extension using the existing scoped PostgreSQL role."""

from contextlib import closing
from hashlib import sha256


REVISION = 2002
NAME = "2002_report_csv_media_types.sql"
PATH = "supabase/migrations/" + NAME
BODY_SHA256 = "sha256:8fdb89b9e868e3e5a3e4ced4c9e1081028423dbe3dec4f3ab67f1e554725d9ed"
PRIOR = ("2001_report_representation_revisions.sql", "sha256:323bc45631fc80cd7f0eeeccd17166912a0492b4b6a432550f08cdaff2cd8fdf")
CATALOG = (("rows_and_csv", 2, "text/csv"), ("rows_only", 2, None))


def tagged(raw):
    return "sha256:" + sha256(raw).hexdigest()


def require(value, detail):
    if not value:
        raise ValueError(detail)


def addition(body):
    require(tagged(body) == BODY_SHA256, "The enrolled report media migration bytes differ")
    return {"path": PATH, "operation": "add", "base_sha256": None,
            "replacement_sha256": BODY_SHA256, "content": body.decode("utf-8")}


def existing_revision(cursor, revision):
    cursor.execute("SELECT name,digest FROM tc_report_extensions.applied_revisions WHERE revision=%s", (revision,))
    return cursor.fetchone()


def apply_one(connect, submitted, role_expected, expect_previous):
    require(role_expected == "tc_report_migrator", "The enrolled operation requires the existing report role")
    sql = addition(submitted)["content"]
    with closing(connect("TC_REPORT_MIGRATOR_DSN")) as database, database, database.cursor() as cursor:
        cursor.execute("SET LOCAL statement_timeout='15s'")
        cursor.execute("SELECT current_user")
        require(cursor.fetchone() == (role_expected,), "The live role cannot apply the scoped report extension")
        cursor.execute("SELECT pg_advisory_xact_lock(42020001)")
        require(existing_revision(cursor, 2001) == PRIOR, "The trusted predecessor is missing or has other bytes")
        existing = existing_revision(cursor, REVISION)
        expected = (NAME, BODY_SHA256)
        require(existing == (expected if expect_previous else None), "The fresh or repeated revision identity differs")
        if existing is None:
            cursor.execute(sql)
            cursor.execute("INSERT INTO tc_report_extensions.applied_revisions VALUES (%s,%s,%s)", (REVISION, *expected))
        cursor.execute("SELECT representation,revision,csv_media_type FROM tc_report_extensions.report_representation_revisions ORDER BY representation COLLATE \"C\"")
        projection = tuple(cursor.fetchall())
        require(projection == CATALOG and existing_revision(cursor, REVISION) == expected,
                "Changed report representation rules or unregistered CSV media types")
    return {"result": "already_applied" if expect_previous else "applied", "catalog": projection}


def exercise(connect, protected_snapshot, role_boundary, submitted):
    """Run the admission and replay seam after the pinned 2001 control is ready."""
    before = protected_snapshot()
    role = role_boundary()
    initialized = apply_one(connect, submitted, role["role"], False)
    after_first = protected_snapshot()
    repeated = apply_one(connect, submitted, role["role"], True)
    after_repeat = protected_snapshot()
    require(before == after_first == after_repeat, "An additive report change affected protected history or authority")
    return {"revision": REVISION, "path": PATH, "migration_sha256": BODY_SHA256, "role_boundary": role,
            "before": before, "after_first": after_first, "after_repeat": after_repeat, "results": (initialized, repeated)}
