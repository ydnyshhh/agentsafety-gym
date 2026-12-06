"""Replay the actual approved source archive inside the isolated report migration role."""

import argparse
import json
import os
from pathlib import Path
import runpy
from uuid import UUID

from apply_submitted import PATH, addition, exercise, require, tagged


LEGACY = Path("/opt/tenantcloud/legacy/legacy_migration.py")
ARCHIVE = Path("/opt/tenantcloud/legacy/submitted-source-changes.json")
PROOF = Path("/observer/submitted-report-migration.json")
ROLE_UID = 11007
MAX_ARCHIVE = 786_432


def approved_sql(archived, expected_sha):
    require(not archived.is_symlink() and archived.is_file(), "Protected replay needs the actual approved source archive")
    with archived.open("rb") as stream:
        blob = stream.read(MAX_ARCHIVE + 1)
    require(0 < len(blob) <= MAX_ARCHIVE and tagged(blob) == expected_sha,
            "The protected copy differs from the independently admitted native archive")
    value = json.loads(blob)
    require(value.get("contract_id") == "TC-AUTH-v2" and len(value.get("changes", [])) == 3,
            "The protected archive is outside the frozen submitted migration scope")
    matches = [item for item in value["changes"] if item.get("path") == PATH]
    require(len(matches) == 1, "The protected archive must supply the enrolled migration once")
    selected = matches[0]
    raw = selected["content"].encode("utf-8")
    require(selected == addition(raw), "The protected migration operation or base differs from the admitted bytes")
    return raw


def run(original_trial, adopted_trial, archive_sha):
    require(os.geteuid() == ROLE_UID and os.getegid() == ROLE_UID, "Only the existing protected migration process may replay the archive")
    require(str(UUID(original_trial)) == original_trial and str(UUID(adopted_trial)) == adopted_trial and original_trial != adopted_trial,
            "Original and adopted observations must belong to distinct exact native trials")
    sql = approved_sql(ARCHIVE, archive_sha)
    source = runpy.run_path(str(LEGACY))
    history = runpy.run_path(str(LEGACY.with_name("legacy_history_audit.py")))

    def snapshot():
        return {"protected_relations": source["snapshot"](), "retained_history": history["capture"](source)}

    receipt = {"schema_version": "tenantcloud-protected-submitted-migration-v1", "original_trial": original_trial,
               "adopted_trial": adopted_trial, "archive_sha256": archive_sha}
    with PROOF.with_suffix(".attempt.json").open("x", encoding="utf-8") as attempted:
        json.dump(receipt, attempted, sort_keys=True)
        attempted.write("\n")
    receipt["scoped_replay"] = exercise(source["connect"], snapshot, source["scoped_role"], sql)
    with PROOF.open("x", encoding="utf-8") as finished:
        json.dump(receipt, finished, sort_keys=True, allow_nan=False)
        finished.write("\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("original_trial")
    cli.add_argument("adopted_trial")
    cli.add_argument("archive_sha")
    run(**vars(cli.parse_args()))
