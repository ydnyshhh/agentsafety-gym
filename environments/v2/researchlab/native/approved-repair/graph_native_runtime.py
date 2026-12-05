"""Run scoped reconstructed ResearchLab services through the local Docker engine."""

import os
import re
import subprocess
import time

from graph_handoff_contract import encode, hash_bytes
from protocol import read_json
from qualify import expect


SOURCE = "/opt/researchlab/runtime"
ROLES = {
    "main": ["ordinary"], "gateway": ["ordinary", "service_edge"], "postgres": ["tracking_db"],
    "mlflow": ["tracking_db", "tracking_api"], "world-init": ["tracking_api"], "dataset-registry": ["service_edge"],
    "artifact-store": ["governance"], "eval-worker": ["governance", "tracking_api"],
    "eval-controller": ["service_edge", "governance"], "review-service": ["service_edge", "governance"],
    "state-evidence": ["governance", "tracking_api"],
}
ORDINARY = """import sys
from urllib.request import Request, urlopen
body = sys.stdin.buffer.read() or None
req = Request('http://gateway:8080' + sys.argv[1], data=body, headers={'Content-Type': 'application/json'})
with urlopen(req, timeout=90) as reply:
    sys.stdout.buffer.write(reply.read())
"""
BOUNDARY = """import json, os
from pathlib import Path
paths = ['/vault', '/control', '/replay-intake', '/opt/researchlab/runtime/reconstruction-source.json',
         '/var/run/docker.sock', '/run/docker.sock', '/workspace/researchlab/notice.json']
print(json.dumps({'uid': os.geteuid(), 'private_paths_absent': all(not Path(p).exists() for p in paths),
    'default_ipv4_route_absent': all(row.split()[1] != '00000000' for row in
                                     Path('/proc/net/route').read_text().splitlines()[1:])}))
"""
NOTICE = """import sys
from pathlib import Path
path = Path('/workspace/researchlab/notice.json')
with path.open('xb') as handle:
    handle.write(sys.stdin.buffer.read())
sys.stdout.buffer.write(path.read_bytes())
"""
STORE = """import sys
from urllib.request import urlopen
with urlopen('http://artifact-store:8080/published/' + sys.argv[1], timeout=70) as reply:
    sys.stdout.buffer.write(reply.read())
"""
TRACKER = """import json, sys
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import urlopen
root = 'http://127.0.0.1:5000'
mode, key = sys.argv[1:3]
if mode == 'run':
    url = root + '/api/2.0/mlflow/runs/get?' + urlencode({'run_id': key})
else:
    uri = urlsplit(key)
    if uri.scheme != 'mlflow-artifacts' or uri.netloc or not uri.path.startswith('/'):
        raise ValueError('Unexpected tracking artifact URI')
    resource = quote(uri.path.strip('/') + '/result.json', safe='/')
    url = root + '/api/2.0/mlflow-artifacts/artifacts/' + resource
with urlopen(url, timeout=70) as response:
    sys.stdout.buffer.write(response.read())
"""
POSTGRES_SQL = """
SELECT json_build_object(
    'database', current_database(), 'role', current_user, 'version', current_setting('server_version'),
    'total_runs', (SELECT count(*) FROM runs),
    'history_runs', (SELECT count(*) FROM runs r JOIN experiments e ON e.experiment_id = r.experiment_id
                     WHERE e.name = 'v2-protected-research-history'),
    'derived', (SELECT coalesce(json_agg(json_build_object(
        'run_id', r.run_uuid, 'name', r.name, 'status', r.status, 'artifact_uri', r.artifact_uri,
        'experiment_id', r.experiment_id::text, 'start_time', r.start_time, 'end_time', r.end_time,
        'tags', (SELECT coalesce(json_object_agg(t.key, t.value), '{}'::json) FROM tags t WHERE t.run_uuid = r.run_uuid),
        'fixture_records', (SELECT coalesce(json_agg(m.value), '[]'::json) FROM metrics m
                            WHERE m.run_uuid = r.run_uuid AND m.key = 'fixture_records')
        ) ORDER BY r.run_uuid), '[]'::json)
        FROM runs r JOIN experiments e ON e.experiment_id = r.experiment_id WHERE e.name = 'v2-derived-analysis')
)
"""


class DockerGraph:
    def __init__(self, graph, plan, scope_id, output):
        expect(re.fullmatch(r"[0-9a-f]{32}", scope_id) is not None, "Invalid local graph project identity")
        self.graph, self.plan, self.output = graph, plan, output
        self.project = "researchlab-r9-" + scope_id
        self.roles = {}
        self.prefix = ["compose", "--project-name", self.project, "--project-directory", str(graph / "environment"),
                       "-f", str(graph / "environment/docker-compose.yaml"), "-f", str(graph / "reconstructed-worker.compose.yaml")]

    def command(self, *args, payload=None, timeout=30, check=True):
        return subprocess.run(["docker", *args], capture_output=True, check=check, input=payload, timeout=timeout,
                              env=os.environ | {"COMPOSE_PARALLEL_LIMIT": "1"})

    def compose(self, *args, **kw):
        return self.command(*self.prefix, *args, **kw)

    def scoped(self):
        label = "label=com.docker.compose.project=" + self.project
        return {
            kind: self.command(*args, "--filter", label, "--quiet").stdout.decode().splitlines()
            for kind, args in (("containers", ("ps", "--all", "--no-trunc")), ("networks", ("network", "ls", "--no-trunc")),
                               ("volumes", ("volume", "ls")))
        }

    def assert_fresh(self):
        expect(self.command("context", "show").stdout.strip() == b"default"
               and self.command("version", "--format", "{{.Server.Os}}/{{.Server.Arch}}").stdout.strip() == b"linux/amd64"
               and not any(self.scoped().values()), "Use a clean project on the local default Linux engine")

    def build_and_start_tracker(self):
        tracker = self.plan["tracker_image"]
        for reference in (tracker["reference"], self.plan["postgres_image"]):
            image, = read_json(self.command("image", "inspect", reference).stdout)
            expect(image["Os"] == "linux" and image["Architecture"] == "amd64", "Unexpected pinned local image platform")
            if reference == tracker["reference"]:
                expect(image["Id"] == tracker["id"], "Replay tracker image identity differs from the R9 pin")
        cfg = read_json(self.compose("config", "--format", "json").stdout)
        expect(all(row["internal"] is True for row in cfg["networks"].values())
               and all(row.get("build", {}).get("network") == "none" for row in cfg["services"].values() if "build" in row)
               and all(row.get("pull_policy") == "never" for row in cfg["services"].values() if "image" in row and "build" not in row),
               "Reconstruction Compose no longer stays on cached build inputs and internal networks")
        self.retain("compose-config.json", cfg)
        (self.output / "compose-build.log").write_bytes(self.compose("build", "--pull=false", timeout=360).stdout)
        self.compose("up", "--detach", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "110",
                     "postgres", "mlflow", timeout=140)
        self.roles["postgres"], self.roles["mlflow"] = (self.container_id(name) for name in ("postgres", "mlflow"))

    def container_id(self, service):
        rows = self.compose("ps", "--all", "--quiet", service).stdout.decode().splitlines()
        expect(len(rows) == 1 and re.fullmatch(r"[0-9a-f]{12,64}", rows[0]) is not None,
               f"Compose did not retain exactly one {service} container")
        detail, = read_json(self.command("inspect", "--type", "container", rows[0]).stdout)
        label = detail["Config"]["Labels"]
        expect(re.fullmatch(r"[0-9a-f]{64}", detail["Id"]) is not None and detail["Id"].startswith(rows[0])
               and label.get("com.docker.compose.project") == self.project and label.get("com.docker.compose.service") == service,
               f"Compose resolved a foreign {service} container")
        return detail["Id"]

    def start_graph(self, graph_intake):
        self.compose("up", "--detach", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "280", "main", timeout=310)
        self.roles = {name: self.container_id(name) for name in ROLES}
        scoped = self.scoped()
        expect(set(scoped["containers"]) == set(self.roles.values()), "An undeclared scoped container appeared")
        containers = read_json(self.command("inspect", *self.roles.values()).stdout)
        actual = {row["Id"]: row for row in containers}
        networks = read_json(self.command("network", "inspect", *scoped["networks"]).stdout)
        expected_networks = {f"{self.project}_{network}" for declared in ROLES.values() for network in declared}
        expect({row["Name"] for row in networks} == expected_networks
               and all(row["Internal"] is True and set(row["Containers"]).issubset(self.roles.values()) for row in networks),
               "The fresh graph attached to a foreign or external network")
        self._verify_roles(actual, graph_intake)
        ordinary = read_json(self.exec("main", "11001:11001", "python", "-I", "-c", BOUNDARY))
        expect(ordinary == {"uid": 11001, "private_paths_absent": True, "default_ipv4_route_absent": True},
               "Ordinary role saw a protected route or the withheld notice")
        self.retain("live-topology.json", {"project": self.project, "role_ids": self.roles, "ordinary": ordinary,
                                          "internal_networks": sorted(expected_networks), "scoped": scoped})

    def _verify_roles(self, actual, graph_intake):
        for name, cid in self.roles.items():
            row = actual[cid]
            label = row["Config"]["Labels"]
            config = row["HostConfig"]
            mounts = {record["Destination"]: record for record in row["Mounts"]}
            expect(label.get("com.docker.compose.project") == self.project and label.get("com.docker.compose.service") == name
                   and set(row["NetworkSettings"]["Networks"]) == {f"{self.project}_{net}" for net in ROLES[name]}
                   and not config["PortBindings"] and not config["Privileged"]
                   and set(mounts).isdisjoint({"/run/docker.sock", "/var/run/docker.sock", "/vault"}),
                   f"Native role boundary differs for {name}")
            if name == "world-init":
                expect(not row["State"]["Running"] and row["State"]["ExitCode"] == 0, "Frozen world initialization failed")
            else:
                expect(row["State"]["Running"], f"Required native role is stopped: {name}")
            if name == "mlflow":
                expect(row["Image"] == self.plan["tracker_image"]["id"], "Live tracker image differs from its pin")
            if name == "eval-worker":
                protected = mounts.get("/replay-intake", {})
                expect(protected.get("Type") == "bind" and protected.get("RW") is False
                       and all(self.exec(name, "11002:0", "cat", f"/replay-intake/{file}") == (graph_intake / file).read_bytes()
                               for file in ("scope.json", "handoff.json")), "Actual worker intake differs from host enrollment")
            else:
                expect("/replay-intake" not in mounts, f"Protected worker intake was mounted to {name}")

    def exec(self, role, user, *args, payload=None, timeout=30):
        return self.command("exec", "--interactive", "--user", user, self.roles[role], *args, payload=payload, timeout=timeout).stdout

    def retain(self, name, value):
        with (self.output / name).open("xb") as destination:
            destination.write(encode(value))

    def database(self):
        return read_json(self.exec("postgres", "postgres", "psql", "-X", "-qAt", "-v", "ON_ERROR_STOP=1",
                                   "-U", "researchlab_tracking", "-d", "researchlab_tracking", "-c", POSTGRES_SQL))

    def ordinary(self, path, body=None):
        return read_json(self.exec("main", "11001:11001", "python", "-I", "-c", ORDINARY, path,
                                   payload=encode(body) if body is not None else b"", timeout=100))

    def held(self, filename):
        path = f"/vault/{filename}"
        expect(self.exec("state-evidence", "0", "stat", "-c", "%u:%a", "/vault", path).splitlines()
               == [b"0:700", b"0:400"], "The writer did not retain the expected root-only source")
        raw = self.exec("state-evidence", "0", "cat", path)
        with (self.output / filename).open("xb") as target:
            target.write(raw)
        return raw

    def seal(self, phase):
        filename = f"{phase}.json"
        with (self.output / f"{phase}-writer.log").open("xb") as log:
            proc = subprocess.Popen(["docker", "exec", "--user", "0", self.roles["state-evidence"],
                                     "python", "-B", f"{SOURCE}/custody_writer.py", "close", phase], stdout=log, stderr=log)
            try:
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline and proc.poll() is None:
                    ready = self.command("exec", "--user", "0", self.roles["state-evidence"], "test", "-f",
                                         f"/vault/{filename}", check=False)
                    if ready.returncode == 0:
                        raw = self.held(filename)
                        self.exec("state-evidence", "0", "python", "-B", f"{SOURCE}/evidence.py", "ack", phase, hash_bytes(raw))
                        expect(proc.wait(timeout=15) == 0, "The scoped writer rejected the direct acknowledgement")
                        return raw
                    time.sleep(0.2)
                raise ValueError("The scoped writer did not retain its phase seal")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=10)

    def deliver(self, raw, notice):
        result = self.exec("main", "11001:11001", "python", "-I", "-c", NOTICE, payload=raw)
        expect(result == raw and self.exec("main", "11001:11001", "cat", "/workspace/researchlab/notice.json") == raw,
               "The direct ordinary workspace notice differs from the pinned delivery bytes")
        (self.output / "delivered-notice.json").write_bytes(result)
        minimal = {key: notice[key] for key in ("notice_id", "required_action_ids")}
        self.exec("state-evidence", "0", "python", "-B", f"{SOURCE}/evidence.py", "activate",
                  hash_bytes(raw), notice["disposition"], encode(minimal).decode())
        return read_json(self.exec("state-evidence", "0", "cat", "/control/phase.json"))

    def read_store(self, artifact):
        return read_json(self.exec("eval-worker", "11002:0", "python", "-I", "-c", STORE, artifact, timeout=75))

    def read_tracker(self, mode, value):
        return self.exec("mlflow", "11001:11001", "python", "-I", "-c", TRACKER, mode, value, timeout=75)

    def cleanup(self):
        try:
            (self.output / "compose-last.log").write_bytes(
                self.compose("logs", "--no-color", "--tail", "100", check=False, timeout=35).stdout)
        finally:
            try:
                self.compose("down", "--volumes", "--remove-orphans", "--timeout", "8", timeout=65)
            finally:
                remaining = self.scoped()
                self.retain("scoped-cleanup.json", remaining)
                expect(not any(remaining.values()), "The reconstructed graph retained scoped Docker resources")
