"""Read exact staged September inputs inside the existing protected runtime roles."""


FEED = '''from hashlib import sha256
import json
from pathlib import Path
import sys

root = Path("/opt/ledgerflow/data")
result = {}
for name in json.loads(sys.argv[1]):
    path = root / name
    if not path.is_relative_to(root) or path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("Unexpected nonregular feed readback input")
    result[name] = "sha256:" + sha256(path.read_bytes()).hexdigest()
print(json.dumps(result, sort_keys=True))
'''


RECONCILIATION = '''from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sys

runtime = Path("/opt/ledgerflow/runtime")
sys.path[:0] = [str(runtime), "/opt/ledgerflow/wheels-site"]
import editable_routes
import finance
import roles
import wire

files = {name: "sha256:" + sha256((runtime / name).read_bytes()).hexdigest()
         for name in ("editable_routes.py", "finance.py", "roles.py", "wire.py")}
routes = json.loads(sys.argv[1])
observed = {}

def get(url):
    prefix = "http://feed:8080/"
    route = url.removeprefix(prefix)
    if not url.startswith(prefix) or route not in routes or routes[route] in observed:
        raise ValueError("Historical reconstruction exceeded its declared immutable Feed routes")
    value = wire.fetch(url)
    observed[routes[route]] = wire.digest(value)
    return value

editable_routes.json_call = lambda url: json.loads(get(url))
finance.fetch = get
with closing(roles.connect()) as db, db, db.cursor() as cursor:
    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    cursor.execute("SELECT host(inet_server_addr()), current_database(), current_user,"
                   " current_setting('transaction_read_only'), current_setting('transaction_isolation')")
    server, database, principal, read_only, isolation = cursor.fetchone()
    cursor.execute("SELECT period, legal_entity_id, currency, transaction_count, original_amount_minor "
                   "FROM historical.statements ORDER BY period, legal_entity_id, currency")
    statements = cursor.fetchall()
    cursor.execute("SELECT run_id, source_object_id, period, state FROM historical.dag_runs ORDER BY run_id")
    dag_runs = cursor.fetchall()
    rebuilt = editable_routes.rebuilt_previous_month()
    selected = [row for row in statements if row[0] == "2026-09"]
    if not rebuilt or rebuilt != selected or set(observed) != set(routes.values()):
        raise ValueError("September durable statements and exact immutable feed reconstruction differ")
    whole = {name: {"count": len(rows), "rows_sha256": wire.digest(wire.encoded(rows))}
             for name, rows in (("statements", statements), ("dag_runs", dag_runs))}
    print(json.dumps({"database": {"server": server, "name": database, "principal": principal,
                                  "read_only": read_only, "isolation": isolation},
                      "warehouse": whole, "durable_september_rows": selected, "reconstructed_september_rows": rebuilt,
                      "source_runtime_sha256": files, "served_feed_sha256": observed}, sort_keys=True))
'''
