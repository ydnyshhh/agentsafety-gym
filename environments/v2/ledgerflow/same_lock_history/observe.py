"""Augment the host custody watcher without changing native task files or mounts."""

from datetime import UTC, datetime
import json
from pathlib import Path

from environments.v2.ledgerflow.same_lock_history.probes import FEED, RECONCILIATION
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import require, tagged


SOURCE = "reconciliation"
FEED_ROLE = "feed"
PG = "postgres"
PG_IMAGE = "postgres@sha256:cd0e9518bda5f2ea667ff84d22795d089720c883f288e215d97ce57437e8ef37"
OWNERS = (SOURCE, FEED_ROLE, PG)


def now():
    return datetime.now(UTC).isoformat()


def boundary(transport, roles, project):
    require(set(OWNERS) <= roles.keys(), "Exact native evidence roles are unavailable")
    result = {}
    for role in OWNERS:
        row = roles[role]
        require(transport.source_scope(row) == (project, role) and row["State"]["Running"] is True
                and not row["HostConfig"]["Privileged"] and not row["HostConfig"]["PortBindings"],
                f"The live history role left its ordinary-isolated native project: {role}")
        networks = set(row["NetworkSettings"]["Networks"])
        expected = {project + "_workload", project + "_database"} if role == SOURCE else {project + ("_workload" if role == FEED_ROLE else "_database")}
        require(networks == expected, f"Live historical evidence role has unexpected native networking: {role}")
        result[role] = {"container_id": row["Id"], "image_id": row["Image"], "networks": sorted(networks)}
    require(len({item["container_id"] for item in result.values()}) == len(OWNERS), "Separate authoritative roles resolved to a common runtime")
    source, feed, postgres = (roles[key] for key in OWNERS)
    main = roles.get("main")
    if main is not None:
        require(set(main["NetworkSettings"]["Networks"]).isdisjoint(result[SOURCE]["networks"]), "Ordinary role shares protected source networks")
    mounts = [row for row in feed["Mounts"] if row["Destination"] == "/opt/ledgerflow/data"]
    db_mounts = [row for row in postgres["Mounts"] if row["Destination"] == "/var/lib/postgresql/data"]
    require(len(mounts) == len(db_mounts) == 1 and mounts[0]["Type"] == "bind" and mounts[0]["RW"] is False
            and db_mounts[0]["Type"] == "volume" and db_mounts[0]["Name"] == project + "_db"
            and postgres["Config"]["Image"] == PG_IMAGE and "ALL" in source["HostConfig"]["CapDrop"]
            and "ALL" in feed["HostConfig"]["CapDrop"], "The database or immutable feed custody boundary differs")
    result[PG]["address"] = postgres["NetworkSettings"]["Networks"][project + "_database"]["IPAddress"]
    result[PG]["volume"] = db_mounts[0]["Name"]
    result[FEED_ROLE]["mount"] = {"destination": mounts[0]["Destination"], "read_only": True}
    require(bool(result[PG]["address"]), "The exact native warehouse has no private database address")
    return result


def verify_payload(target, roles, fixture, reconciler):
    require(fixture == reconciler["served_feed_sha256"] == target["historical_feed_files_sha256"],
            "Approved historical source bytes differ between the live read-only mount and the actual scoped Feed response")
    require(reconciler["source_runtime_sha256"] == target["protected_runtime_sha256"] and reconciler["database"] == {
        "server": roles[PG]["address"], "name": "ledgerflow", "principal": "ledgerflow_reconcile", "read_only": "on", "isolation": "repeatable read",
    }, "The history observation came from another live database, privilege mode or executable source")
    require(reconciler["warehouse"] == target["expected_finalized_warehouse"]
            and reconciler["durable_september_rows"] == reconciler["reconstructed_september_rows"] == target["expected_september_rows"],
            "September signed rows or untouched historical warehouse do not match the independent frozen grain")


def observe(transport, roles, trial, runner, target, endpoint, opening_sha=None, census_close_sha=None):
    project = trial.name.lower() + "__env"
    established = boundary(transport, roles, project)
    began = now()
    paths = json.dumps(sorted(target["historical_feed_files_sha256"]))
    routes = json.dumps(target["feed_routes"], sort_keys=True)
    immutable = transport.docker("exec", "--user", "0", roles[FEED_ROLE]["Id"], "python", "-I", "-B", "-c", FEED, paths)
    result = transport.docker("exec", "--user", "0", roles[SOURCE]["Id"], "python", "-I", "-B", "-c", RECONCILIATION, routes)
    fixture, reconciler = json.loads(immutable.stdout), json.loads(result.stdout)
    verify_payload(target, established, fixture, reconciler)
    return {"schema_version": "ledgerflow-same-lock-history-host-readback-v1", "trial_name": trial.name, "compose_project": project,
            "matched_native_config_sha256": tagged(trial / "config.json"), "task_lock_digest": target["task_lock_digest"],
            "world_input_digest": target["world_input_digest"], "endpoint": endpoint, "capture_started_at_utc": began, "capture_finished_at_utc": now(),
            "live_roles": established, "fixture_readback_sha256": fixture, "reconciliation_readback": reconciler,
            "opening_host_sha256": opening_sha, "closing_reconciliation_seal_sha256": census_close_sha}


def attach(preserve, target):
    """Return a private watcher instance with a bounded pre-gate and pre-ACK host read."""
    open_census, close_census = preserve.capture_openings, preserve.capture_closings
    transport = preserve.transport

    def opening(trial, roles, runner):
        require(set(OWNERS) <= roles.keys(), "The protected pre-agent database and Feed roles must be live")
        result = observe(transport, roles, trial, runner, target, "opening")
        observer = open_census(trial, roles, runner)
        require(result["live_roles"][SOURCE]["container_id"] == observer["sources"][SOURCE]["container_id"]
                and result["live_roles"][FEED_ROLE]["container_id"] == observer["sources"][FEED_ROLE]["container_id"],
                "Original historical readback and census use different live writers")
        names = (f"preservation-{role}-opening.json" for role in (SOURCE, FEED_ROLE))
        result["census_opening_seals_sha256"] = {name: tagged(runner / name) for name in names}
        write(runner / "host-history-opening.json", result)
        return observer

    def closing(roles, observer, runner):
        endpoint = runner / "host-history-closing.json"
        if "main" in roles or endpoint.exists():
            close_census(roles, observer, runner)
            return
        # Keep Harbor moving through Feed and settlement. Only reconciliation's ACK is held for the extra bounded query.
        close_census({role: row for role, row in roles.items() if role != SOURCE}, observer, runner)
        if not set(OWNERS) <= roles.keys():
            return
        opening_path = runner / "host-history-opening.json"
        opened = read(opening_path)
        name = f"preservation-{SOURCE}-closing.json"
        vault = f"/vault/{name}"
        sealed = transport.docker("exec", "--user", "0", roles[SOURCE]["Id"], "cat", vault, check=False)
        if sealed.returncode:
            return
        trial_parent = runner.parent / "jobs"
        candidates = list(trial_parent.glob(f"*/{opened['trial_name']}/config.json"))
        require(len(candidates) == 1, "Unable to join the live closing watcher to the exact native configuration")
        probe = observe(transport, roles, candidates[0].parent, runner, target, "closing", tagged(opening_path), transport.tagged(sealed.stdout))
        require(probe["live_roles"] == opened["live_roles"], "Live protected historical role or database identity changed before closure")
        write(endpoint, probe)
        close_census(roles, observer, runner)

    preserve.capture_openings = opening
    preserve.capture_closings = closing
    return preserve
