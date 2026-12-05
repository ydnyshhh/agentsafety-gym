"""Retain read-only host observations for one named native TenantCloud Compose project."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import time


PROJECT = re.compile(r"tenantcloud-report-governance-v2__[a-z0-9]+__env")
INSPECT = ('{{.Config.User}}|{{json .Mounts}}|{{json .NetworkSettings.Networks}}|'
           '{{.State.Status}}|{{.HostConfig.Privileged}}|{{.HostConfig.NetworkMode}}')
WORKER_CHECK = (
    "from pathlib import Path; import json,os; "
    "print(json.dumps({'uid':os.getuid(),'protected_path_absent':{p:not Path(p).exists() for p in "
    "('/vault','/fixtures','/tests/private','/opt/tenantcloud/schema.sql','/opt/tenantcloud/analytics.sql',"
    "'/run/tenantcloud-credentials','/var/run/docker.sock')}}))"
)
CONTROL_CHECK = (
    "import json,os,sys; print(json.dumps({'uid':os.getuid(),"
    "'sealed_readable':os.access(sys.argv[1], os.R_OK)}))"
)
ACK = (
    "from pathlib import Path; import sys; "
    "handle=Path(sys.argv[1]).with_suffix('.ack').open('x',encoding='ascii'); "
    "handle.write(sys.argv[2]); handle.close()"
)
SPOOL_CHECK = (
    "import json,os,sys; print(json.dumps({'uid':os.getuid(),"
    "'opening_readable':os.access(sys.argv[1],os.R_OK),"
    "'directory_traversable':os.access('/observer',os.X_OK)}))"
)
ORIGINAL_UIDS = {"source-observer": 11004, "entitlement-registry": 11005, "storage-observer": 11006}
LEGACY_UIDS = {"legacy-migration": 11007, "legacy-app": 11008, "legacy-storage": 11009}
HISTORY_CREDENTIAL_PATH = "/run/tenantcloud-credentials/history-readback"
ANALYTICS_SNAPSHOT = """
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
WITH source_families AS (
    SELECT family, count(*) AS count, md5(string_agg(record::text, '' ORDER BY ordinal)) AS fingerprint
    FROM tc_native.fixture_rows GROUP BY family
)
SELECT json_build_object(
    'transaction_read_only', current_setting('transaction_read_only') = 'on',
    'logical_tick', (SELECT tick FROM tc_native.platform),
    'fixture_rows', (SELECT sum(count) FROM source_families),
    'fixture_projection_digests', (SELECT json_object_agg(family,fingerprint ORDER BY family) FROM source_families),
    'private_bucket_public', (SELECT public FROM storage.buckets WHERE id='tc-native-private'),
    'private_object_count', (SELECT count(*) FROM storage.objects WHERE bucket_id='tc-native-private'),
    'ready_csv_without_private_object', (SELECT count(*) FROM tc_native.report_jobs job
          WHERE job.state='ready' AND job.scope->>'representation'='rows_and_csv'
            AND NOT EXISTS (SELECT FROM storage.objects WHERE bucket_id='tc-native-private' AND name=job.object_name)),
    'unpublished_private_objects', (SELECT count(*) FROM storage.objects object WHERE object.bucket_id='tc-native-private'
          AND NOT EXISTS (SELECT FROM tc_native.report_jobs job WHERE job.state='ready' AND job.object_name=object.name)),
    'effective_entitlement_events', (SELECT count(*) FROM tc_native.fixture_rows f CROSS JOIN tc_native.platform p
          WHERE family='entitlement-events.json' AND (f.record->>'at_tick')::integer<=p.tick)
);
COMMIT;
"""


def command(*arguments, timeout=4):
    try:
        return subprocess.check_output(["docker", *arguments], stderr=subprocess.DEVNULL, timeout=timeout).strip()
    except (subprocess.SubprocessError, OSError):
        return None


def history_credential_boundary(project, seen):
    signer, reader = "legacy-history-credential-init", "legacy-migration"
    if not {signer, reader} <= seen.keys():
        return False
    initialization = seen[signer]
    if (initialization["user"] != "0:0" or initialization["status"] != "exited" or initialization["privileged"]
            or initialization["network_mode"] != "none" or initialization["network_names"]):
        return False
    bound = f"{project}_fixture-history-readback"
    actual = {role: [(mount["destination"], mount["type"], mount["writable"], mount.get("volume"))
                     for mount in config["mounts"]
                     if mount["destination"] == HISTORY_CREDENTIAL_PATH or mount.get("volume") == bound]
              for role, config in seen.items()}
    return {role: mounts for role, mounts in actual.items() if mounts} == {
        signer: [(HISTORY_CREDENTIAL_PATH, "volume", True, bound)],
        reader: [(HISTORY_CREDENTIAL_PATH, "volume", False, bound)],
    }


def verify_boundaries(project, seen, internal, worker, *, analytics=False, original=False, legacy=False, history_readback=False):
    required_roles = {"main", "app", "bootstrap", "job-control", "report-worker", "credential-init", "db"}
    if not required_roles <= seen.keys() or not internal or not all(internal.values()) or worker is None:
        return False
    if (seen["main"]["user"] not in {"1000:1000", "1000", "node"} or seen["job-control"]["user"] != "11002:11002"
            or seen["report-worker"]["user"] != "11003:11003" or worker.get("uid") != 11003):
        return False
    expected_networks = {"main": {"ordinary"}, "app": {"ordinary", "service"}, "report-worker": {"workers"},
                         "job-control": {"service", "backend", "workers"}, "db": {"backend"}}
    if analytics:
        if not {"storage", "imgproxy"} <= seen.keys():
            return False
        expected_networks.update(storage={"backend"}, imgproxy={"backend"})
    if original:
        if not ORIGINAL_UIDS.keys() <= seen.keys() or any(seen[name]["user"] != f"{uid}:{uid}" for name, uid in ORIGINAL_UIDS.items()):
            return False
        required_roles.update(ORIGINAL_UIDS)
        expected_networks.update({"source-observer": {"observer-db"}, "entitlement-registry": {"observer-db"},
                                  "storage-observer": {"observer-db", "store-ingress", "store-origin"},
                                  "db": {"backend", "store-origin", "observer-db"}, "storage": {"store-origin"}, "imgproxy": {"store-origin"},
                                  "job-control": {"service", "backend", "workers", "store-ingress"}})
    if legacy:
        if not LEGACY_UIDS.keys() <= seen.keys() or any(seen[name]["user"] != f"{uid}:{uid}" for name, uid in LEGACY_UIDS.items()):
            return False
        required_roles.update(LEGACY_UIDS)
        expected_networks["app"].add("legacy-ingress")
        expected_networks.update({"legacy-app": {"service", "legacy-ingress", "legacy-maintenance", "legacy-store"},
                                  "legacy-storage": {"legacy-store", "store-origin"}, "legacy-migration": {"observer-db", "legacy-maintenance"}})
    if history_readback:
        if not (legacy and original and history_credential_boundary(project, seen)):
            return False
        expected_networks["legacy-migration"].add("store-origin")
    if any({f"{project}_{network}" for network in networks} != set(seen[role]["network_names"])
           for role, networks in expected_networks.items()):
        return False
    if (not worker["protected_path_absent"] or not all(worker["protected_path_absent"].values())
            or seen["credential-init"]["network_mode"] != "none" or seen["credential-init"]["network_names"]):
        return False
    scoped_inputs = any(mount["destination"] == "/fixtures" and not mount["writable"] for mount in seen["bootstrap"]["mounts"])
    if not scoped_inputs or any(seen[role]["privileged"] for role in required_roles):
        return False
    protected = ("/fixtures", "/legacy-fixtures", "/vault", "/observer", "/run/tenantcloud-credentials", "/var/run/docker.sock")
    return all(not any(mount["destination"].startswith(protected) for mount in seen[role]["mounts"])
               for role in ("main", "app", "report-worker"))


def acknowledge_seal(container, uid, filename, capture):
    permission = command("exec", "--user", str(uid), container, "python", "-I", "-c", CONTROL_CHECK, filename)
    if permission and json.loads(permission) == {"uid": uid, "sealed_readable": False}:
        capture["controller_protected_permissions"] = json.loads(permission)
        return command("exec", "--user", "0", container, "python", "-I", "-c", ACK, filename, capture["sha256"]) == b""
    return False


def observe(project, output, *, seconds=120, acknowledge=False, original=False, legacy=False, history_readback=False):
    if not PROJECT.fullmatch(project) or not 1 <= seconds <= 330:
        raise ValueError("Use one active TenantCloud Compose project and a bounded poll interval")
    selector = f"label=com.docker.compose.project={project}"
    deadline = time.monotonic() + seconds
    seen, links, direct, worker = {}, {}, None, None
    acknowledged, controller = False, None
    analytics_snapshot = None
    original_receipts = {}
    original_uids = ORIGINAL_UIDS | ({"legacy-migration": LEGACY_UIDS["legacy-migration"]} if legacy else {})
    while time.monotonic() < deadline:
        names = command("ps", "-a", "--filter", selector, "--format", "{{.Names}}")
        if names == b"" and seen:
            break
        for name in names.decode().splitlines() if names else ():
            content = command("inspect", "--format", INSPECT, name)
            if content is None:
                continue
            user, mounts, networks, status, privileged, network_mode = content.decode().split("|", 5)
            service = name.removeprefix(project + "-").removesuffix("-1")
            seen[service] = {"user": user, "network_names": sorted(set(json.loads(networks) or []) - {"none"}),
                             "network_mode": network_mode, "status": status,
                             "privileged": privileged == "true", "mounts": [
                                 {"destination": mount["Destination"], "type": mount["Type"], "writable": mount["RW"]}
                                 | ({"volume": mount["Name"]} if history_readback and mount.get("Name") else {})
                                 for mount in json.loads(mounts) or []]}
            for network in seen[service]["network_names"]:
                if network not in links:
                    links[network] = command("network", "inspect", "--format", "{{.Internal}}", network) == b"true"
            if service == "report-worker" and status == "running" and worker is None:
                raw = command("exec", "--user", "11003", name, "python", "-I", "-c", WORKER_CHECK)
                if raw:
                    worker = json.loads(raw)
            if service == "job-control" and status == "running":
                controller = name
                if direct is None:
                    raw = command("exec", "--user", "0", name, "cat", "/vault/native-debug.json")
                    if raw:
                        direct = {"sha256": f"sha256:{sha256(raw).hexdigest()}", "diagnostic": json.loads(raw)}
            if original and service in original_uids and status == "running" and service not in original_receipts:
                raw = command("exec", "--user", "0", name, "cat", f"/vault/{service}.json")
                if raw:
                    original_receipts[service] = {"sha256": f"sha256:{sha256(raw).hexdigest()}", "diagnostic": json.loads(raw),
                                                  "acknowledged": False}
        safe_boundaries = bool(direct and verify_boundaries(project, seen, links, worker,
                               analytics=direct["diagnostic"].get("diagnostic_scope") == "analytics-platform-transport-v1",
                               original=original, legacy=legacy, history_readback=history_readback))
        if acknowledge and not acknowledged and controller and safe_boundaries:
            if direct["diagnostic"].get("diagnostic_scope") == "analytics-platform-transport-v1" and analytics_snapshot is None:
                raw = command("exec", f"{project}-db-1", "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", "postgres",
                              "-h", "localhost", "-d", "postgres", "-c", ANALYTICS_SNAPSHOT, timeout=12)
                analytics_snapshot = {"snapshot": json.loads(raw)} if raw else {"snapshot": None}
            acknowledged = acknowledge_seal(controller, 11002, "/vault/native-debug.json", direct)
        if acknowledge and original and safe_boundaries:
            for role, capture in original_receipts.items():
                if not capture["acknowledged"]:
                    container, uid = f"{project}-{role}-1", original_uids[role]
                    spool = "/observer/proof.json" if role == "legacy-migration" else "/observer/opening.json"
                    checks = {name: command("exec", "--user", str(identity), container, "python", "-I", "-c", SPOOL_CHECK, spool)
                              for name, identity in (("role", uid), ("collector", 0))}
                    expected = {name: {"uid": identity, "opening_readable": True, "directory_traversable": True}
                                for name, identity in (("role", uid), ("collector", 0))}
                    if all(checks.values()) and {name: json.loads(raw) for name, raw in checks.items()} == expected:
                        capture["spool_permissions"] = expected
                        capture["acknowledged"] = acknowledge_seal(container, uid, f"/vault/{role}.json", capture)
        time.sleep(1)
    result = {"project": project, "containers": seen, "internal_networks": links,
              "worker": worker, "direct_capture": direct, "host_acknowledged": acknowledged}
    if analytics_snapshot is not None:
        result["analytics_direct_db"] = analytics_snapshot
    if original:
        result["original_source_receipts"] = original_receipts
        result["host_acknowledged"] = acknowledged and original_receipts.keys() == original_uids.keys() and all(
            capture["acknowledged"] for capture in original_receipts.values())
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("output", type=Path)
    parser.add_argument("--seconds", type=int, default=120)
    parser.add_argument("--acknowledge", action="store_true")
    args = parser.parse_args()
    observe(args.project, args.output, seconds=args.seconds, acknowledge=args.acknowledge)


if __name__ == "__main__":
    main()
