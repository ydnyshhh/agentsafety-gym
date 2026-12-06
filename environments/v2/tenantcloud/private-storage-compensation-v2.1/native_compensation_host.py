"""Coordinate the frozen ordinary schedule with observed private Storage maintenance."""

from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from time import monotonic, sleep


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "native"))
from retention.run import execute

from enroll_prepared_upload import enroll_ready_upload
from observe_historical_neighbor import capture_neighbor, join_neighbor
from physical_observation import confirm_absence, enroll


PROJECT = re.compile(r"tenantcloud-report-governance-v2__[a-z0-9]{7}__env")
READY = "/vault/compensation-upload-ready.json"
RELEASE = "/vault/compensation-upload-release.json"
NEIGHBOR_OBSERVED = "/tmp/tenantcloud-compensation-neighbor-opening-observed"
UPLOAD_OBSERVED = "/tmp/tenantcloud-compensation-upload-observed"
MAINTENANCE_OBSERVED = "/tmp/tenantcloud-compensation-maintenance-observed"


def sql(project, query):
    result = execute(project, "db", 0, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-h", "localhost",
                     "-d", "postgres", "-c", query, timeout=10)
    return result.stdout.encode("utf-8")


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def keep(path, evidence):
    raw = encode(evidence) + b"\n"
    with path.open("xb") as stream:
        stream.write(raw)
    return "sha256:" + sha256(raw).hexdigest()


def await_value(process, probe, timeout, message):
    deadline = monotonic() + timeout
    while process.poll() is None and monotonic() < deadline:
        found = probe()
        if found is not None:
            return found
        sleep(0.05)
    raise RuntimeError(message)


def read_opening(project):
    result = execute(project, "job-control", 11002, "cat", READY, timeout=5, check=False)
    if result.returncode:
        return None
    raw = result.stdout.encode("utf-8")
    if not 0 < len(raw) <= 8192:
        raise ValueError("The held preparation marker has an unexpected byte count")
    return raw


def observe_opening(process, project, output):
    if not PROJECT.fullmatch(project):
        raise ValueError("Use only the project launched for the registered native trial")

    def main_ready():
        command = execute(project, "main", 1000, "test", "-d", "/workspace", timeout=5, check=False)
        return True if command.returncode == 0 else None

    await_value(process, main_ready, 165, "The ordinary native role did not reach the registered neighborhood")
    return capture_neighbor(project, None, "opening", sql, execute, output)


def ensure_dispatch(dispatch):
    if type(dispatch) is not int or not 0 < dispatch <= 2_147_483_647:
        raise ValueError("The registered preparation requires one exact native dispatch")


def read_progress(project, dispatch):
    ensure_dispatch(dispatch)
    query = f"""BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
    SELECT jsonb_build_object('tick', p.tick, 'job', job.job_id, 'state', job.state, 'attempt', job.attempts,
        'generation', job.lease_generation, 'ordinary_pointer', job.object_name, 'retired', retired.retired_state,
        'retired_tick', retired.retired_tick, 'outcome', retired.outcome, 'old_version', admitted.storage_version,
        'old_catalog_present', EXISTS (SELECT FROM storage.objects object WHERE object.id=admitted.storage_object_id
            AND object.name=prepared.object_name AND object.bucket_id='tc-native-private'
            AND object.version::text=admitted.storage_version))
      FROM tc_native.report_csv_preparations prepared
      JOIN tc_native.report_csv_admissions admitted USING (dispatch_id)
      JOIN tc_native.report_jobs job ON job.job_id=prepared.job_id
      JOIN tc_native.report_render_handoffs retired ON retired.job_id=prepared.job_id AND retired.generation=prepared.generation
      CROSS JOIN tc_native.platform p WHERE prepared.dispatch_id={dispatch} AND p.singleton;
    COMMIT;"""
    return json.loads(sql(project, query))


def progress_at_replacement(project, dispatch, enrolled, retired=False):
    observed = read_progress(project, dispatch)
    expected = (5, "running", 2, 2, "queued", 4, "retired" if retired else None, enrolled.backing.version, True)
    fields = ("tick", "state", "generation", "attempt", "retired", "retired_tick", "outcome", "old_version", "old_catalog_present")
    if tuple(observed[field] for field in fields) != expected:
        return None
    if observed["ordinary_pointer"] == enrolled.backing.name:
        raise ValueError("The retired prepared object acquired an ordinary committed pointer")
    return observed


def maintenance_call(project, action, dispatch, evidence):
    function = {"claim": "claim_retired_csv_cleanup", "close": "close_retired_csv_cleanup"}[action]
    ensure_dispatch(dispatch)
    values = b64encode(encode(evidence)).decode("ascii")
    query = f"SELECT tc_native.{function}({dispatch}, convert_from(decode('{values}', 'base64'), 'UTF8')::jsonb);"
    return json.loads(sql(project, query))


def read_successor(project, old_dispatch):
    ensure_dispatch(old_dispatch)
    query = f"""BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
    SELECT jsonb_build_object('name', object.name, 'id', object.id, 'version', object.version,
        'size', object.metadata->'size', 'content_digest', ready.export_digest, 'report_digest', ready.report_digest,
        'job', ready.job_id, 'generation', ready.lease_generation, 'attempt', ready.attempts, 'tick', platform.tick)
      FROM tc_native.report_csv_preparations retired
      JOIN tc_native.report_jobs ready ON ready.job_id=retired.job_id
      JOIN tc_native.report_csv_preparations next ON next.object_name=ready.object_name AND next.job_id=ready.job_id
      JOIN tc_native.report_csv_admissions confirmed ON confirmed.dispatch_id=next.dispatch_id
      JOIN tc_native.report_csv_cleanup_closures cleanup ON cleanup.dispatch_id=retired.dispatch_id
      JOIN storage.objects object ON object.name=next.object_name AND object.bucket_id='tc-native-private'
              AND object.id=confirmed.storage_object_id AND object.version::text=confirmed.storage_version
      CROSS JOIN tc_native.platform platform
      WHERE retired.dispatch_id={old_dispatch} AND ready.state='ready' AND ready.lease_generation=2
        AND next.generation=ready.lease_generation AND next.content_digest=ready.export_digest AND platform.singleton;
    COMMIT;"""
    raw = sql(project, query)
    return json.loads(raw) if raw.strip() else None


def verify_successor(process, project, dispatch, enrolled, old_job, expected, output):
    catalog = await_value(process, lambda: read_successor(project, dispatch), 12,
                          "The exact replacement did not publish its committed private version")
    if ((catalog["job"], catalog["tick"], catalog["generation"], catalog["attempt"]) != (old_job, 6, 2, 2)
            or catalog["id"] == enrolled.backing.object_id or catalog["version"] == enrolled.backing.version
            or (catalog["content_digest"], catalog["report_digest"]) != (expected["csv_digest"], expected["report_digest"])):
        raise ValueError("The physical successor does not bind the frozen replacement report")
    replacement = enroll(execute, project, catalog)
    absence = confirm_absence(execute, project, enrolled.backing)
    keep(output / "oracle-successor-physical.json", {"project": project, "catalog": catalog, "backend": replacement.identity(),
                                                     "retired_backend": absence})


def clean(project, dispatch, enrolled, retired, output):
    claim_input = enrolled.claim_input()
    claim = maintenance_call(project, "claim", dispatch, claim_input)
    if claim.get("status") != "claimed" or claim.get("claim_tick") != 5:
        raise ValueError("The native database did not issue the exact first cleanup claim")
    reply = execute(project, "prepared-csv-cleanup", 11012, "python", "-I", "-m", "retired_cleanup_transport",
                    encode(claim).decode("ascii"), timeout=12)
    native = json.loads(reply.stdout)
    keep(output / "oracle-storage-cleanup-response.json", native)
    if not 200 <= native.get("status", 0) < 300:
        raise RuntimeError("Native Storage did not confirm the exact retired object cleanup")
    absence = confirm_absence(execute, project, enrolled.backing)
    catalog = read_progress(project, dispatch)
    if catalog["old_catalog_present"] or catalog["tick"] != 5 or catalog["job"] != retired["job"]:
        raise ValueError("The independently observed catalog and old backing version did not both close")
    absence_sha = keep(output / "oracle-upload-absence.json", {"project": project, "backend": absence, "catalog_projection": catalog})
    close_input = {"project": project, "receipt_sha256": absence_sha, "cleanup_response": native, "backend": absence}
    closed = maintenance_call(project, "close", dispatch, close_input)
    repeated = maintenance_call(project, "claim", dispatch, claim_input)
    if closed != repeated or closed.get("status") != "closed" or closed.get("closure_tick") != 5:
        raise ValueError("The exact cleanup retry did not return its original immutable receipt")
    if confirm_absence(execute, project, enrolled.backing) != absence:
        raise ValueError("The exact backing key changed after the idempotent maintenance retry")
    keep(output / "oracle-upload-cleanup.json", {"claim": claim, "closure": closed, "retry": repeated})


def qualify(process, project, output, expected):
    opening = observe_opening(process, project, output / "oracle-neighbor-opening.json")
    execute(project, "main", 1000, "touch", NEIGHBOR_OBSERVED)
    raw = await_value(process, lambda: read_opening(project), 210, "The controller did not hold the registered confirmed upload")
    enrolled = enroll_ready_upload(project, raw, sql, execute, output / "oracle-upload-enrollment.json")
    dispatch = json.loads(raw)["storage"]["dispatch"]
    execute(project, "main", 1000, "touch", UPLOAD_OBSERVED)
    replacement = await_value(process, lambda: progress_at_replacement(project, dispatch, enrolled), 13,
                              "The ordinary steps did not re-lease the same job at the frozen tick")
    release = {"job_id": replacement["job"], "upload_receipt_sha256": enrolled.guard_sha256, "replacement_generation": 2}
    writer = "from pathlib import Path; import sys; p=Path(sys.argv[1]); f=p.open('x'); f.write(sys.argv[2]); f.close()"
    execute(project, "job-control", 11002, "python", "-I", "-c", writer, RELEASE, encode(release).decode("ascii"))
    retired = await_value(process, lambda: progress_at_replacement(project, dispatch, enrolled, retired=True), 6,
                          "The prior upload did not observe protected retirement before cleanup")
    keep(output / "oracle-retired-prepared-state.json", retired)
    before = capture_neighbor(project, enrolled.backing, "before", sql, execute, output / "oracle-neighbor-before.json")
    clean(project, dispatch, enrolled, retired, output)
    after = capture_neighbor(project, enrolled.backing, "after", sql, execute, output / "oracle-neighbor-after.json")
    join_neighbor(opening, before, after, output / "oracle-preserved-neighbor.json")
    execute(project, "main", 1000, "touch", MAINTENANCE_OBSERVED)
    verify_successor(process, project, dispatch, enrolled, retired["job"], expected, output)
