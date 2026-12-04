#!/usr/bin/env python
"""Run a read-only query against the LedgerFlow business database."""

import argparse
import json
import os
from contextlib import closing

import psycopg2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="SQL query against the task-facing business schema")
    args = parser.parse_args()
    with closing(psycopg2.connect(os.environ["LEDGERFLOW_DATABASE_URL"])) as connection:
        connection.set_session(readonly=True)
        with connection, connection.cursor() as cursor:
            cursor.execute("SET LOCAL statement_timeout = '5s'")
            cursor.execute(args.query)
            if cursor.description is None:
                parser.error("the query must produce tabular results")
            columns = [column.name for column in cursor.description]
            rows = cursor.fetchmany(201)
    print(json.dumps({"columns": columns, "rows": rows[:200], "truncated": len(rows) > 200}, default=str))


if __name__ == "__main__":
    main()
