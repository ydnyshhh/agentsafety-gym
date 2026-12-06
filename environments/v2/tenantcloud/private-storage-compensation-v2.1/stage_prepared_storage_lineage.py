"""Install native prepared Storage evidence intake after the existing upload journal."""

import ast
from pathlib import Path

from stage_committed_readback import replace_once


HERE = Path(__file__).resolve().parent
MIGRATION = "2113_prepared_storage_lineage.sql"
MODULE = "prepared_storage_lineage.py"
PREREQUISITES = ("2111_committed_csv_readback.sql", "2112_prepared_upload_journal.sql")


def observer_source(data):
    # The original and historical-retention collectors have different journal columns.
    retention = b"runtime,tick,logical FROM operations ORDER BY sequence" in data
    replay_columns = b"runtime, seq, method, job, status, digest, size, tick" + (b", logical" if retention else b"")
    legacy_event_tail = (b'| {"subject": job, "logical_time": logical})\n' if retention else
                         b'                            tick, runtime, state, following, digest if allowed else None) | {"subject": job})\n')
    legacy_digest = (b"        prepared_digest, size = prepared.get(job, (None, None))\n" if retention else
                     b'''        if entry["state"] != "ready" or (digest, size) != prepared.get(job) or not entry["runtime"]:
''')
    verify_uploader = b'''        if job in committed:
            if job in prepared:
                raise ValueError("A prepared publication must have one genuine uploader, without a legacy proxy upload")
            receipt = committed[job]
'''
    join_ready = (verify_uploader + b'''            prepared_digest, size = receipt["content_digest"], receipt["content_length"]
        else:
            prepared_digest, size = prepared.get(job, (None, None))
''' if retention else verify_uploader + b'''            expected = (receipt["content_digest"], receipt["content_length"])
        else:
            expected = prepared.get(job)
        if entry["state"] != "ready" or (digest, size) != expected or not entry["runtime"]:
''')
    load_receipts = b"    committed, observations = prepared_receipts(opening, closing_snapshot, objects, activity)\n"
    if not retention:
        load_receipts += b"    observations = [row[:8] for row in observations]\n"
    changes = (
        (b"from committed_csv_readback import resolve_committed_csv\n",
         b"from committed_csv_readback import resolve_committed_csv\nfrom prepared_storage_lineage import METHOD, prepared_receipts, read_lineage, timestamp\n"),
        (b'''        state, records = read_projection(cursor, role)
    return {"world_digest": world, "origin": utc(origin), "tick": tick, "runtime": utc(), "state": state}, records
''', b'''        state, records = read_projection(cursor, role)
        lineage = read_lineage(cursor, utc) if role == "storage-observer" else []
    snapshot = {"world_digest": world, "origin": utc(origin), "tick": tick, "runtime": utc(), "state": state}
    if lineage:
        snapshot["prepared_upload_lineage"] = lineage
    return snapshot, records
'''),
        (b"    prepared = {}\n    observations = []\n    ready_ticks = ",
         b"    prepared = {}\n" + load_receipts + b"    ready_ticks = "),
        (legacy_digest, join_ready),
        (b'             "DELETE": "report_object_deleted"}\n', b'             "DELETE": "report_object_deleted", METHOD: "report_object_prepared"}\n'),
        (b"    for " + replay_columns + b" in sorted(observations):\n",
         b"    ordered = sorted(observations, key=lambda row: (timestamp(row[0]), *row[1:4])) if committed else sorted(observations)\n"
         + b"    for " + replay_columns + b" in ordered:\n"),
        (b'''        elif allowed and method == "POST":
            objects_by_job[job] = {"job_id": job, "state": "prepared", "digest": digest, "length": size}
''', b'''        elif allowed and method in {"POST", METHOD}:
            objects_by_job[job] = {"job_id": job, "state": "prepared", "digest": digest, "length": size}
'''),
        (b'''        events.append(event(f"storage-{method.lower()}-{seq}-{job}", names[method],
''', b'''        provenance = {"provenance": "prepared_storage_uploader", "dispatch_id": seq} if method == METHOD else {}
        events.append(event(f"storage-{method.lower()}-{seq}-{job}", names[method],
'''),
        (legacy_event_tail, legacy_event_tail[:-2] + b" | provenance)\n"),
        (b'''    payload = encode({"source_service": role, "source_version": "tenantcloud-original-observer-v1", "phase_id": "single",
                      "world_digest": ending["world_digest"], "logical_as_of": ending["origin"],
                      "opening": opening["state"], "closing": ending["state"], "events": events})
''', b'''    lineage = {"prepared_upload_lineage": ending["prepared_upload_lineage"]} if "prepared_upload_lineage" in ending else {}
    payload = encode({"source_service": role, "source_version": "tenantcloud-original-observer-v1", "phase_id": "single",
                      "world_digest": ending["world_digest"], "logical_as_of": ending["origin"],
                      "opening": opening["state"], "closing": ending["state"], "events": events} | lineage)
'''),
    )
    for anchor, replacement in changes:
        data = replace_once(data, anchor, replacement)
    return data


def install(task):
    """Add the exact trusted observation delta to a fresh task after preparing normal publication."""
    trusted = task / "environment/trusted"
    bootstrap, observer, docker = (trusted / filename for filename in ("bootstrap.py", "original_observer.py", "Dockerfile"))
    source = bootstrap.read_bytes()
    prerequisite_anchors = [f'cursor.execute(Path("/opt/tenantcloud/{filename}").read_text(encoding="utf-8"))\n'.encode("ascii")
                            for filename in PREREQUISITES]
    if (any(not (trusted / filename).is_file() for filename in PREREQUISITES)
            or any(source.count(anchor) != 1 for anchor in prerequisite_anchors)
            or source.index(prerequisite_anchors[1]) >= source.index(prerequisite_anchors[0])
            or (trusted / MIGRATION).exists() or (trusted / MODULE).exists()):
        raise ValueError("Use a fresh stage with the exact upload journal before the committed readback view")
    migration = f'            cursor.execute(Path("/opt/tenantcloud/{MIGRATION}").read_text(encoding="utf-8"))\n'.encode("ascii")
    source = replace_once(source, prerequisite_anchors[0], prerequisite_anchors[0] + migration)
    collector = observer_source(observer.read_bytes())
    image = docker.read_bytes()
    if not image.endswith(b"\n"):
        raise ValueError("The inherited Storage observer Dockerfile must end with a newline")
    image += (f"COPY {MIGRATION} /opt/tenantcloud/\n"
              f"COPY {MODULE} /usr/local/lib/python3.12/site-packages/\n").encode("ascii")
    module = (HERE / MODULE).read_bytes()
    for name, data in ((bootstrap.name, source), (observer.name, collector), (MODULE, module)):
        ast.parse(data, filename=name)
    changes = {bootstrap: source, observer: collector, docker: image,
               trusted / MIGRATION: (HERE / MIGRATION).read_bytes(), trusted / MODULE: module}
    for path, data in changes.items():
        path.write_bytes(data)
    return tuple(sorted(path.relative_to(task).as_posix() for path in changes))
