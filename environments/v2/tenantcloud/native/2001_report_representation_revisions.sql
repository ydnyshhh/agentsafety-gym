CREATE TABLE tc_report_extensions.report_representation_revisions (
    representation text PRIMARY KEY CHECK (representation IN ('rows_only', 'rows_and_csv')),
    revision integer NOT NULL CHECK (revision > 0)
);

INSERT INTO tc_report_extensions.report_representation_revisions(representation, revision)
VALUES ('rows_only', 2), ('rows_and_csv', 2);

GRANT SELECT ON tc_report_extensions.report_representation_revisions TO tc_native_control;
