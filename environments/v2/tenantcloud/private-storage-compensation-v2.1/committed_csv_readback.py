"""Resolve an ordinary authenticated export to its exact committed prepared CSV."""

from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
import re


PREPARED_READ = re.compile(r"/object/authenticated/tc-native-private/(tenantcloud-preparation-v21/[1-9][0-9]{0,9}/[1-9][0-9]{0,18}\.csv)")
REPORT = re.compile(r"report-[a-f0-9]{32}")
DIGEST = re.compile(r"sha256:[a-f0-9]{64}")
MAX_BODY = 1_048_576


@dataclass(frozen=True)
class CommittedCSV:
    job_id: str
    digest: str
    length: int

    def matches(self, body):
        return len(body) == self.length and "sha256:" + sha256(body).hexdigest() == self.digest


def resolve_committed_csv(method, path, repeatable_read):
    """Use the existing protected observer connection; Supabase still authorizes the read."""
    match = PREPARED_READ.fullmatch(path) if method == "GET" else None
    if match is None:
        return None
    with closing(repeatable_read()) as db, db, db.cursor() as cursor:
        cursor.execute("""SELECT job_id,export_digest,object_bytes FROM tc_observation.report_objects
                          WHERE committed_prepared_name=%s AND state='ready'""", (match[1],))
        rows = cursor.fetchmany(2)
    if not rows:
        return None
    if len(rows) != 1:
        raise ValueError("The prepared object did not resolve to one committed report")
    job, checksum, size = rows[0]
    if (not isinstance(job, str) or not REPORT.fullmatch(job) or not isinstance(checksum, str) or not DIGEST.fullmatch(checksum)
            or not isinstance(size, str) or not re.fullmatch(r"[1-9][0-9]{0,6}", size) or int(size) > MAX_BODY):
        raise ValueError("The committed report projection lacks an exact bounded CSV identity")
    return CommittedCSV(job, checksum, int(size))
