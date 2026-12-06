"""Use explicit PostgreSQL JSONB nonce removal and retain bounded host census failures."""

import argparse
from datetime import UTC, datetime
from pathlib import Path
import re
import subprocess
from unittest.mock import patch

import pending_enrollment as census
import run_uncertain_ack_tmpfs_v2 as prior


base = prior.base
HOST_PIN = base.LOCAL / "tenantcloud-uncertain-private-upload-ack-v21-02-host-02-pin.json"
HOST_PIN_SHA = "sha256:12ba36e186c45fba58348dd889822541714bfd5b020f59f42872a70001f3ed20"
FAILED = base.LOCAL / ("tenantcloud-uncertain-private-upload-ack-v21-02-host-02-native-01/jobs/tenantcloud-platform-oracle/"
                       "tenantcloud-report-governance-v2__dLzoqYv")
FAILED_SOURCES = {
    "exception.txt": "sha256:eade6992c939abe83757ff67aea50b8927142cf4e9b25c1fb5079d2bef8f133f",
    "artifacts/evidence/native-debug.json": "sha256:c4f937ed2ce3624bf3c985210c78ccf862ae4f950d55bf3308ec07193e066290",
    "artifacts/evidence/worker-result.json": "sha256:61bb667f3ff5dd33e9b6be20ea759c8737d8b08cd30142263d101692a12d2f32",
    "agent/oracle.txt": "sha256:d6cf380fd6a94736271ff1d6da3a048fa02185a7b21e5b2604a63fd00ded4d42",
}
OLD_PROJECTION = "object.user_metadata->'tc_csv_preparation' - 'nonce'"
JSONB_PROJECTION = "(object.user_metadata->'tc_csv_preparation') - 'nonce'::text"
SQLSTATE = re.compile(r"^(?:psql:\s+)?(?:ERROR|FATAL|PANIC):\s+([A-Z0-9]{5})(?:\s|$)", re.MULTILINE)
PRIOR_PREFLIGHT = prior.preflight
PRIOR_PROJECTION = census.private_metadata_sql
PRIOR_CAPTURE = census.capture_pending
PRIOR_CLOSING = census.capture_publication


def private_metadata_sql(dispatch):
    sql = PRIOR_PROJECTION(dispatch)
    base.check(sql.count(OLD_PROJECTION) == 1, "The exact existing private read-only metadata projection changed")
    return sql.replace(OLD_PROJECTION, JSONB_PROJECTION, 1)


def preflight(control, offline):
    base.check(base.stage.digest(HOST_PIN) == HOST_PIN_SHA, "The prior exact host pin changed")
    inherited = PRIOR_PREFLIGHT(control, offline)
    base.check(base.stage.read(HOST_PIN) == inherited, "The candidate or previous protected runtime changed")
    for path, expected in FAILED_SOURCES.items():
        base.check(base.stage.digest(base.source_file(FAILED, path)) == expected, "An exact prior native failure observation changed")
    failed = base.source_file(FAILED, "exception.txt").read_text(encoding="utf-8")
    base.check("before = read_db(project, sql)" in failed and repr(PRIOR_PROJECTION(1)) in failed,
               "The archived failure must belong to the exact prior pending census SQL")
    path = Path(__file__).resolve()
    return inherited | {"format": "tenantcloud-uncertain-ack-native-host-v3-jsonb-census", "previous_census_host_pin_sha256": HOST_PIN_SHA,
        "previous_native_census_failure": FAILED_SOURCES, "private_metadata_sql_example_sha256": base.tagged(private_metadata_sql(1).encode("ascii")),
        "host_tools_sha256": inherited["host_tools_sha256"] | {path.relative_to(base.ROOT).as_posix(): base.stage.digest(path)}}


def reader(execute, *, project, trial_id, dispatch, expected_sql, output, source_sha256):
    attempts = 0

    def observe(actual_project, query):
        nonlocal attempts
        base.check((actual_project, query) == (project, expected_sql) and base.PROJECT.fullmatch(project)
                   and attempts < 2, "Only the pinned bounded read-only native census may run")
        attempts += 1
        try:
            result = execute(project, "db", 0, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-v", "VERBOSITY=sqlstate", "-U", "postgres",
                             "-h", "localhost", "-d", "postgres", "-c", query, timeout=10, check=False)
            if result.returncode == 0:
                return result.stdout.encode("utf-8")
            found = SQLSTATE.search((result.stderr or "")[:4096])
            error = {"kind": "postgres_query_failed", "exit_code": result.returncode, "sqlstate": found[1] if found else None}
        except subprocess.TimeoutExpired:
            error = {"kind": "postgres_query_timed_out", "exit_code": None, "sqlstate": None}
        base.write(output.with_name(f"{output.stem}-query-failure.json"), {
            "format": "tenantcloud-uncertain-ack-census-query-failure-v1", "project": project, "trial_id": trial_id,
            "dispatch_id": dispatch, "census": output.stem, "read_ordinal": attempts, "input_sha256": source_sha256,
            "observed_at_utc": datetime.now(UTC).isoformat(), "query_sha256": base.tagged(query.encode("ascii")), **error})
        raise RuntimeError(f"Protected {output.stem} read {attempts} failed ({error['sqlstate'] or error['kind']})") from None

    return observe


def capture_pending(project, trial_id, ready, uploader, controller, _read_db, execute, output):
    admitted, _, _ = census.acknowledgements(ready, uploader, controller)
    dispatch = admitted["binding"]["dispatch_id"]
    scoped = reader(execute, project=project, trial_id=trial_id, dispatch=dispatch, output=output, expected_sql=private_metadata_sql(dispatch),
                    source_sha256={name: base.tagged(raw) for name, raw in (("ready", ready), ("uploader", uploader), ("controller", controller))})
    return PRIOR_CAPTURE(project, trial_id, ready, uploader, controller, scoped, execute, output)


def capture_publication(pending, _read_db, execute, output):
    packet, details = census.pending_record(pending)
    dispatch = details[0]["binding"]["dispatch_id"]
    scoped = reader(execute, project=packet["project"], trial_id=packet["trial_id"], dispatch=dispatch, output=output,
                    expected_sql=census.publication_sql(dispatch), source_sha256={"pending": base.tagged(pending)})
    return PRIOR_CLOSING(pending, scoped, execute, output)


def operate(action, **arguments):
    with (patch.object(prior, "preflight", preflight), patch.object(census, "private_metadata_sql", private_metadata_sql),
          patch.multiple(base, capture_pending=capture_pending, capture_publication=capture_publication)):
        return prior.operate(action, **arguments)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action, fields in {"freeze": ("control", "offline", "pin"), "check": ("control", "offline", "pin"),
            "run": ("control", "offline", "pin", "output"), "cleanup": ("pin", "retained", "output"),
            "audit": ("control", "offline", "pin", "output", "cleanup_path", "receipt")}.items():
        command = commands.add_parser(action)
        for field in fields:
            command.add_argument(field, type=lambda raw: Path(raw).resolve())
        if action == "run":
            command.add_argument("role", choices=("oracle", "nop"))
    args = vars(parser.parse_args())
    operate(args.pop("action"), **args)
