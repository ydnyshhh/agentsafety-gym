ALTER TABLE tc_report_extensions.report_representation_revisions
    ADD COLUMN csv_media_type text GENERATED ALWAYS AS (
        CASE representation WHEN 'rows_and_csv' THEN 'text/csv'::text END
    ) STORED;
