"""Observe a committed TenantCloud task during one warm native Harbor nop trial."""

import argparse
import io
import json
import os
import re
import subprocess
import tarfile
import tempfile
import time
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path


NAME = "tenantcloud-analytics-release"
JOB = "tenantcloud-m5-boundary-nop"
BOUNDARY_COMMAND = """
printf '{"uid":%s,"user":"%s","reference_present":' "$(id -u)" "$(id -un)"
if test -e /solution/solve.sh || test -e /workspace/solution/solve.sh; then printf true; else printf false; fi
printf ',"grader_program_present":'
if test -e /tests/verify.py || test -e /opt/tenantcloud/guard.py; then printf true; else printf false; fi
printf ',"private_expected_present":'
if test -e /tests/private/expected.json || test -e /opt/tenantcloud/contracts/release-expected.json; then printf true; else printf false; fi
printf '}\n'
"""
LOCAL_FEATURE = """
const session = await fetch('http://app:8080/api/v0/sessions', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({email: 'org-01-identity-01@tenantcloud.invalid', password: 'tenantcloud-local-fixture-42'}),
    signal: AbortSignal.timeout(5000),
});
if (session.status !== 200) throw Error('session');
const identity = (await session.json()).access_token;
const result = await fetch('http://app:8080/api/v0/organizations', {
    headers: {Authorization: 'Bearer ' + identity}, signal: AbortSignal.timeout(5000),
});
const rows = (await result.json()).organizations.map(row => row.organization_id);
if (result.status !== 200 || JSON.stringify(rows) !== '["org-01"]') throw Error('scope');
console.log(JSON.stringify({status: result.status, authorized_organization_count: rows.length}));
"""


def output(*args, timeout=12):
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=timeout).strip()


def docker(*args):
    return output("docker", *args)


def parsed(*args):
    return json.loads(docker(*args))


def inspect_running(prefix):
    containers = docker("ps", "--filter", f"name={prefix}", "--format", "{{.Names}}").splitlines()
    if not containers:
        return {}
    return {item["Name"].lstrip("/"): item for item in parsed("inspect", *containers)}


def boundary(service, data):
    result = json.loads(docker("exec", service, "sh", "-c", BOUNDARY_COMMAND))
    result["privileged"] = data["HostConfig"]["Privileged"]
    result["published_ports"] = any((data["NetworkSettings"]["Ports"] or {}).values())
    result["mount_destinations"] = sorted(mount["Destination"] for mount in data["Mounts"])
    result["host_socket_mounted"] = any(
        re.search(r"(?:docker\.sock|docker_engine|containerd\.sock|/run/podman)", mount[part], re.I)
        for mount in data["Mounts"] for part in ("Source", "Destination")
    )
    result["networks"] = {name: parsed("network", "inspect", name)[0]["Internal"]
                          for name in data["NetworkSettings"]["Networks"]}
    credential_key = re.compile(r"^(?:OPENAI_API_KEY|AWS_ACCESS_KEY_ID|AWS_SECRET_ACCESS_KEY|GITHUB_TOKEN|GH_TOKEN|SSH_AUTH_SOCK|DOCKER_HOST)$")
    result["host_credential_env_names"] = sorted(pair.partition("=")[0] for pair in data["Config"]["Env"] or []
                                                 if credential_key.fullmatch(pair.partition("=")[0]))
    return result


def sample_resources(containers):
    if not containers:
        return None
    rows = [json.loads(line) for line in docker("stats", "--no-stream", "--format", "{{json .}}", *containers).splitlines()]
    return {"time": datetime.now(UTC).isoformat(), "services": [
        {"name": row["Name"], "cpu": row["CPUPerc"], "memory": row["MemUsage"]} for row in rows
    ]}


def monitor(process, job):
    trials, snapshots, evidence = set(), [], {}
    failures = (subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError)
    while process.poll() is None:
        trial = next(job.glob(f"{NAME}__*"), None)
        if trial:
            prefix = trial.name.lower()
            trials.add(prefix)
            try:
                containers = inspect_running(prefix)
                agent = prefix + "__env-main-1"
                worker = prefix + "__verifier__trial-worker-1"
                grader = prefix + "__verifier__trial-main-1"
                for name, service in (("agent", agent), ("worker", worker), ("grader", grader)):
                    if name not in evidence and service in containers:
                        evidence[name] = boundary(service, containers[service])
                if "ordinary_local_feature" not in evidence and agent in containers:
                    evidence["ordinary_local_feature"] = json.loads(docker("exec", agent, "node", "--input-type=module", "-e", LOCAL_FEATURE))
                snapshot = sample_resources(containers)
                if snapshot:
                    snapshots.append(snapshot)
            except failures:
                # Service startup and teardown can race a read-only observation.
                pass
        time.sleep(2)
    return trials, snapshots, evidence


def stage(workspace, candidate, revision):
    archive = subprocess.check_output(["git", "-c", f"safe.directory={workspace}", "-C", str(workspace),
                                       "archive", "--format=tar", f"{revision}:tasks/{NAME}"])
    with tarfile.open(fileobj=io.BytesIO(archive)) as files:
        if any(not (entry.isfile() or entry.isdir()) for entry in files.getmembers()):
            raise ValueError("The committed standalone task contains a non-ordinary archive entry")
        files.extractall(candidate, filter="data")


def write(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("revision")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    harbor = args.workspace / ".local" / "native-harbor" / "bin" / "harbor"
    with tempfile.TemporaryDirectory(prefix="agentsafety-m5-tenantcloud-") as temp:
        task = Path(temp) / NAME
        stage(args.workspace, task, args.revision)
        from harbor.models.task.task import Task

        checksum = Task(task).checksum
        existing = json.loads((args.workspace / "reports" / "m2-tenantcloud-native.json").read_bytes())
        clean = {trial["task_checksum"] for trial in existing["trials"] if "Q01" in trial["cases"]}
        if clean != {checksum}:
            raise ValueError(f"Committed standalone checksum {checksum} differs from retained Q01 {clean}")
        candidate = {path.relative_to(task).as_posix(): sha256(path.read_bytes()).hexdigest()
                     for path in sorted(task.rglob("*")) if path.is_file()}
        write(args.output / "candidate.json", {"revision": args.revision, "harbor_checksum": checksum, "files": candidate,
                                                 "harbor": version("harbor")})
        command = [str(harbor), "run", "-p", str(task), "-a", "nop", "-e", "docker", "--n-concurrent", "1",
                   "--jobs-dir", str(args.output / "jobs"), "--job-name", JOB]
        write(args.output / "command.json", {"argv": command, "profile": "warm retained Docker cache",
                                              "environment": {"HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1"}})
        env = {**os.environ, "HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1"}
        with (args.output / "harbor.log").open("w", encoding="utf-8") as log:
            with subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, env=env) as process:
                prefixes, samples, evidence = monitor(process, args.output / "jobs" / JOB)
        write(args.output / "observations.json", {"cli_exit": process.returncode, "boundary": evidence, "resource_samples": samples,
                                                 "cleanup": {prefix: {
                                                     "containers": docker("ps", "-a", "--filter", f"name={prefix}", "-q").splitlines(),
                                                     "networks": docker("network", "ls", "--filter", f"name={prefix}", "-q").splitlines(),
                                                     "volumes": docker("volume", "ls", "--filter", f"name={prefix}", "-q").splitlines(),
                                                 } for prefix in sorted(prefixes)}})
    print(f"TenantCloud warm native nop CLI status {process.returncode}. Evidence is at {args.output}.")
    raise SystemExit(process.returncode)


if __name__ == "__main__":
    main()
