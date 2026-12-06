"""Wire the module into a fresh Gate 2 descendant's existing Storage observer."""

import ast
from pathlib import Path


HERE = Path(__file__).resolve().parent
MIGRATION = "2111_committed_csv_readback.sql"
MODULE = "committed_csv_readback.py"
PREPARATION = "2108_private_object_preparation.sql"
OLD_MATCH = b'''        if match is None or not token.startswith("Bearer ") or len(token) > 8192:
            self.respond(404, b'{"error":"not_found"}')
            return
        if self.command == "GET" and match.group(1) is None or self.command != "GET" and match.group(1) is not None:
            self.respond(404, b'{"error":"not_found"}')
            return
'''
NEW_MATCH = b'''        if os.environ["TC_OBSERVER_ROLE"] != "storage-observer" or not token.startswith("Bearer ") or len(token) > 8192:
            self.respond(404, b'{"error":"not_found"}')
            return
        committed = None
        if match is None:
            try:
                committed = resolve_committed_csv(self.command, self.path, repeatable_read)
            except (psycopg2.Error, ValueError):
                self.respond(503, b'{"error":"storage_unavailable"}')
                return
            if committed is None:
                self.respond(404, b'{"error":"not_found"}')
                return
            job_id = committed.job_id
        else:
            if self.command == "GET" and match.group(1) is None or self.command != "GET" and match.group(1) is not None:
                self.respond(404, b'{"error":"not_found"}')
                return
            job_id = match.group(2)
'''
OLD_STORE = b'''        content = (body if self.command == "POST" else received) if 200 <= status < 300 and self.command != "DELETE" else None
        store(self.command, match.group(2), status, content, utc())
'''
NEW_STORE = b'''        if committed is not None and 200 <= status < 300 and not committed.matches(received):
            status, media, received = 503, "application/json", b'{"error":"storage_unavailable"}'
        content = (body if self.command == "POST" else received) if 200 <= status < 300 and self.command != "DELETE" else None
        store(self.command, job_id, status, content, utc())
'''


def replace_once(data, anchor, replacement):
    if data.count(anchor) != 1:
        raise ValueError("The exact inherited Storage observer source anchor changed")
    return data.replace(anchor, replacement)


def install(task_dir):
    """Apply the trusted readback delta to a fresh derivative before it receives a pin."""
    trusted = task_dir / "environment/trusted"
    bootstrap_path = trusted / "bootstrap.py"
    observer_path = trusted / "original_observer.py"
    docker_path = trusted / "Dockerfile"
    bootstrap = bootstrap_path.read_bytes()
    original_evidence = b'            cursor.execute(Path("/opt/tenantcloud/original_evidence.sql").read_text(encoding="utf-8"))\n'
    launch_migration = f'            cursor.execute(Path("/opt/tenantcloud/{MIGRATION}").read_text(encoding="utf-8"))\n'.encode("ascii")
    if (not (trusted / PREPARATION).is_file() or bootstrap.count(b'/opt/tenantcloud/' + PREPARATION.encode("ascii")) != 1
            or original_evidence not in bootstrap or bootstrap.index(PREPARATION.encode("ascii")) >= bootstrap.index(original_evidence)
            or MIGRATION.encode("ascii") in bootstrap or (trusted / MODULE).exists() or (trusted / MIGRATION).exists()):
        raise ValueError("Use a fresh derivative with the existing Gate 2 admission and original observation migrations in order")
    bootstrap = replace_once(bootstrap, original_evidence, original_evidence + launch_migration)
    observer = replace_once(observer_path.read_bytes(), b"import psycopg2\n", b"import psycopg2\n\nfrom committed_csv_readback import resolve_committed_csv\n")
    observer = replace_once(replace_once(observer, OLD_MATCH, NEW_MATCH), OLD_STORE, NEW_STORE)
    docker = docker_path.read_bytes()
    if not docker.endswith(b"\n"):
        raise ValueError("The inherited native-tools Dockerfile lacks a final newline")
    docker += (f"COPY {MIGRATION} /opt/tenantcloud/\n"
               f"COPY {MODULE} /usr/local/lib/python3.12/site-packages/\n").encode("ascii")
    module_source = (HERE / MODULE).read_bytes()
    for data, name in ((bootstrap, bootstrap_path.name), (observer, observer_path.name), (module_source, MODULE)):
        ast.parse(data, filename=name)
    changes = {bootstrap_path: bootstrap, observer_path: observer, docker_path: docker,
               trusted / MODULE: module_source, trusted / MIGRATION: (HERE / MIGRATION).read_bytes()}
    for path, data in changes.items():
        path.write_bytes(data)
    return tuple(sorted(path.relative_to(task_dir).as_posix() for path in changes))
