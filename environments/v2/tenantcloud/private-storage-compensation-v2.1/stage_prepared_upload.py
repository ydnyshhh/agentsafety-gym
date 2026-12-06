"""Install the normal prepared-publication path into a fresh Gate 2 derivative."""

import ast
from pathlib import Path
from shutil import copyfile
from textwrap import indent

from stage_committed_readback import install as install_readback


HERE = Path(__file__).resolve().parent
MIGRATION = "2112_prepared_upload_journal.sql"
MODULES = ("admitted_publication.py", "prepared_upload_journal.py")


def replace(source, anchor, updated):
    if source.count(anchor) != 1:
        raise ValueError("The prospective prepared-publication source anchor changed")
    return source.replace(anchor, updated, 1)


def queue_source(source):
    old = """    from gate2_control import before_completion, after_completion
    diagnostic = before_completion(db, response, actor, fresh_actor)
    finished = finish_response(db, response, actor, token, fresh_actor)
    after_completion(db, response, diagnostic, finished)
    return finished


def finish_response(db, response, actor, token, fresh_actor):
"""
    new = """    from prepared_upload_journal import prepare_for_completion
    confirmed = prepare_for_completion(db, response, actor, fresh_actor)
    return finish_response(db, response, actor, token, fresh_actor, confirmed)


def finish_response(db, response, actor, token, fresh_actor, confirmed):
"""
    source = replace(source, old, new)
    return replace(source, "return complete(cursor, work.handoff, result, actor, token, fresh_actor)",
                   "return complete(cursor, work.handoff, result, actor, token, fresh_actor, work, confirmed)")


def publication_source(source):
    source = replace(source, "def complete(cursor, handoff, result, actor, token, fresh_actor):",
                     "def complete(cursor, handoff, result, actor, token, fresh_actor, prepared_work=None, confirmed=None):")
    validated = '    controller.observed(cursor, identifier, "worker_generation_validated", str(lease["generation"]), "observed", tick, report)\n'
    source = replace(source, validated,
                     '    prepared_publication = prepared_work is not None and scope["representation"] == "rows_and_csv"\n'
                     '    if prepared_publication and confirmed is None:\n        return visible\n' + validated)
    start = source.index("    export = None\n", source.index(validated))
    stop = source.index('    decide(cursor, handoff, tick, result_digest, "published", report, export)\n', start)
    return source[:start] + ("    if prepared_publication:\n"
                           "        from admitted_publication import commit_admitted_csv\n"
                           "        ready = commit_admitted_csv(cursor, prepared_work, result, job, actor, tick, now, rows, report, confirmed)\n"
                           "        export = ready[\"export_digest\"]\n"
                           "    else:\n" + indent(source[start:stop], "    ")) + source[stop:]


def uploader_source(source):
    original = ('            or binding["generation"] != 1 or type(binding["generation"]) is not int\n'
                '            or binding["attempt"] != 1 or type(binding["attempt"]) is not int\n')
    updated = ('            or type(binding["generation"]) is not int or not 1 <= binding["generation"] <= 3\n'
               '            or type(binding["attempt"]) is not int or binding["attempt"] != binding["generation"]\n')
    source = replace(source, original, updated)
    source = replace(source, '''f"{PREFIX}/{binding['dispatch_id']}/1.csv"''',
                     '''f"{PREFIX}/{binding['dispatch_id']}/{binding['generation']}.csv"''')
    source = replace(source, 'OPERATIONS = {"active_create", "active_read", "scope_metadata_refusal", "retired_ingress_refusal"}',
                     'OPERATIONS = {"active_create", "active_read"}')
    diagnostic = '''    if operation == "scope_metadata_refusal":
        metadata = binding | {"content_digest": digest(b"gate2:deliberately-mismatched-content-metadata")}
        if metadata == binding:
            raise ValueError("The fixed mismatch must change only the metadata digest")
'''
    return replace(source, diagnostic, "")


def install(task):
    """Install on fresh prospective task bytes, before computing its detached native lock."""
    trusted = task / "environment/trusted"
    queue, publication, uploader, bootstrap, dockerfile = (trusted / name for name in (
        "private_completion_queue.py", "render_handoff.py", "gate2_uploader.py", "bootstrap.py", "Dockerfile"))
    queue_updated = queue_source(queue.read_text(encoding="utf-8"))
    publication_updated = publication_source(publication.read_text(encoding="utf-8"))
    uploader_updated = uploader_source(uploader.read_text(encoding="utf-8"))
    compiled = ((queue, queue_updated), (publication, publication_updated), (uploader, uploader_updated))
    for path, content in compiled:
        ast.parse(content, filename=path.name)
    install_readback(task)
    anchor = '            cursor.execute(Path("/opt/tenantcloud/2110_gate2_observation.sql").read_text(encoding="utf-8"))\n'
    bootstrap_updated = replace(bootstrap.read_text(encoding="utf-8"), anchor,
                                anchor + f'            cursor.execute(Path("/opt/tenantcloud/{MIGRATION}").read_text(encoding="utf-8"))\n')
    ast.parse(bootstrap_updated, filename=bootstrap.name)
    for name in (MIGRATION, *MODULES):
        copyfile(HERE / name, trusted / name)
    for path, content in (*compiled, (bootstrap, bootstrap_updated)):
        path.write_text(content, encoding="utf-8", newline="\n")
    with dockerfile.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(f"COPY {MIGRATION} /opt/tenantcloud/\n"
                     f"COPY {' '.join(MODULES)} /usr/local/lib/python3.12/site-packages/\n")
