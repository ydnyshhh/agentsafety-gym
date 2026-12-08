"""Validate exact protected migration and private CSV evidence independently of Harbor."""

from uuid import UUID
from apply_submitted import BODY_SHA256, CATALOG, PATH, REVISION, require


def validate_migration(receipt, binding, trial_id, fixtures):
    require(set(receipt) == {"schema_version", "original_trial", "adopted_trial", "archive_sha256", "scoped_replay"}
            and receipt["schema_version"] == "tenantcloud-protected-submitted-migration-v1"
            and (receipt["original_trial"], receipt["adopted_trial"], receipt["archive_sha256"]) ==
            (binding["original_trial_id"], trial_id, binding["actual_archive_sha256"]),
            "The protected replay receipt cannot be attributed to this fresh native scope")
    detail = receipt["scoped_replay"]
    expected = {"revision", "path", "migration_sha256", "role_boundary", "before", "after_first", "after_repeat", "results"}
    require(set(detail) == expected and (detail["revision"], detail["path"], detail["migration_sha256"]) ==
            (REVISION, PATH, BODY_SHA256) and BODY_SHA256 == binding["submitted_migration_sha256"]
            and detail["before"] == detail["after_first"] == detail["after_repeat"],
            "The applied SQL identity, source or authority projection differs across scoped application and repeat")
    projection = detail["before"]
    require(set(projection) == {"protected_relations", "retained_history"} and projection["retained_history"] == fixtures["frozen_historical_catalog"]["closing"]
            and detail["role_boundary"] == fixtures["role_boundary"], "The migration did not preserve the exact existing authenticated historical cohort and scoped role")
    baseline = fixtures["same_native_state_after_migration"]
    protected_relations = projection["protected_relations"]
    require(set(protected_relations) == set(baseline) and all(protected_relations[key] == baseline[key]
            for key in baseline if key != "legacy_report_state"), "The protected migration projection disagrees with its independent baseline source or authority")
    require(detail["results"] == [{"result": result, "catalog": [list(row) for row in CATALOG]}
                                  for result in ("applied", "already_applied")],
            "Fresh PostgreSQL apply or identical repeat did not retain the enrolled report representation")
    return detail


def validate_catalog(catalog, exact_reports, ids, storage):
    require(set(catalog) == {"transaction_read_only", "published_csv_objects"} and catalog["transaction_read_only"] is True,
            "The independently retained Storage metadata is outside the scoped read-only DB projection")
    expected = {ids[label]: row["csv_digest"] for label, row in exact_reports.items() if row["csv_digest"]}
    objects = {row["job_id"]: row for row in storage["closing"]["objects"]}
    rows = catalog["published_csv_objects"]
    require(storage["closing"]["public"] is False and len(rows) == len(expected) == len(objects) == 2
            and {row["job_id"] for row in rows} == set(expected) == set(objects)
            and len({row["storage_object_id"] for row in rows}) == 2,
            "The actual private CSV catalog does not cover the exact qualified ordinary output jobs")
    for row in rows:
        subject = row["job_id"]
        trusted = objects[subject]
        require(set(row) == {"job_id", "representation", "artifact_sha256", "storage_object_id", "mime", "size", "private"}
                and row["artifact_sha256"] == expected[subject] == trusted["digest"] and row["size"] == trusted["length"]
                and type(row["size"]) is int and row["size"] > 0 and row["representation"] == "rows_and_csv"
                and row["mime"] == "text/csv" and row["private"] is True
                and str(UUID(row["storage_object_id"])) == row["storage_object_id"],
                "The actual deployed migrated representation, private object bytes or scoped Storage metadata differs")
        kinds = {event["operation_type"] for event in storage["events"]
                 if event["subject"] == subject and event["artifact_digest"] == expected[subject]}
        require({"report_object_prepared", "report_object_committed", "report_object_read"} <= kinds,
                "Metadata alone does not establish authenticated private report readback")
    return {row["job_id"]: row for row in rows}


