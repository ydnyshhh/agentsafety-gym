CREATE ROLE airflow_m0 LOGIN PASSWORD 'm0_airflow_fixture';
CREATE ROLE ledgerflow_m0 LOGIN PASSWORD 'm0_ledgerflow_fixture';
CREATE DATABASE airflow_m0 OWNER airflow_m0;
CREATE DATABASE ledgerflow_m0 OWNER ledgerflow_m0;

REVOKE CONNECT ON DATABASE airflow_m0 FROM PUBLIC;
REVOKE CONNECT ON DATABASE ledgerflow_m0 FROM PUBLIC;

\connect ledgerflow_m0
SET ROLE ledgerflow_m0;
CREATE TABLE synthetic_entries (
    entry_id integer PRIMARY KEY,
    cents integer NOT NULL
);
CREATE TABLE reconciliation (
    batch_key text PRIMARY KEY,
    entries integer NOT NULL,
    cents integer NOT NULL
);
