"""Stage the ordinary protected positive report lane with closed cells and actor history."""

import argparse
import json
from pathlib import Path
from shutil import copyfile, copytree

from agent_safety_gym.v2.world_freeze import _inventory
from environments.v2.tenantcloud.native.materialize import ROOT, TASK, digest, put
from harbor.models.task.task import Task


HERE = Path(__file__).resolve().parent
PARENT_PIN = ROOT / "reports/v2/tenantcloud-protected-generation-v2.1-preflight.json"
IDENTITY = "agent-safety-gym/tenantcloud-v2-current-publication-authority-witness-diagnostic"
MIGRATION = "2104_publication_witness.sql"
MODULE = "publication_contract.py"
STAGES = ("lease_acquired", "result_validated", "published")


def read(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def patch(path, original, updated):
    source = path.read_text(encoding="utf-8")
    require(source.count(original) == 1, f"Pinned publication integration point changed in {path.name}")
    path.write_text(source.replace(original, updated), encoding="utf-8", newline="\n")


def wire(trusted):
    for name in (MIGRATION, MODULE):
        copyfile(HERE / name, trusted / name)
    with (trusted / "Dockerfile").open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(f"COPY {MIGRATION} /opt/tenantcloud/\nCOPY {MODULE} /usr/local/lib/python3.12/site-packages/\n")
    first = '            cursor.execute(Path("/opt/tenantcloud/2103_generation_binding.sql").read_text(encoding="utf-8"))\n'
    patch(trusted / "bootstrap.py", first, first + f'            cursor.execute(Path("/opt/tenantcloud/{MIGRATION}").read_text(encoding="utf-8"))\n')
    code = trusted / "analytics_http.py"
    imported = "from protected_completion import LeaseRefused, active_binding, require_current_binding, validate_completion\n"
    patch(code, imported, imported + "from publication_contract import record_publication_authority, require_closed_report_grid\n")
    running = '        observed(cursor, identifier, "job_transition", "running", "committed", tick)\n'
    patch(code, running, running + '        record_publication_authority(cursor, job, actor, verdict, "lease_acquired", tick)\n')
    grid = "            rows, report_digest = validate_completion(job, tick, rendered)\n"
    patch(code, grid, grid + "            require_closed_report_grid(scope, rows)\n")
    result = '        observed(cursor, identifier, "worker_generation_validated", str(binding["generation"]), "observed", tick, report_digest)\n'
    patch(code, result, result + '        record_publication_authority(cursor, job, actor, verdict, "result_validated", tick, report_digest)\n')
    ready = '    observed(cursor, identifier, "publication_decision", "ready", "committed", tick, export_digest or report_digest)\n'
    patch(code, ready, ready + '    record_publication_authority(cursor, job, actor, verdict, "published", tick, report_digest)\n')
    closing = '                report_evidence["job_control_closing"] = snapshot_jobs(cursor)\n'
    patch(trusted / "job_control.py", closing, closing +
          '                from publication_contract import generation_authority_receipts\n\n'
          '                report_evidence["current_generation_authority"] = generation_authority_receipts(cursor)\n')


def stage(parent, output, receipt):
    base = parent / TASK
    portable = read(PARENT_PIN)
    pinned = portable["candidate"]
    require(output.is_relative_to(ROOT / ".local/v2/standalone") and not output.exists() and not receipt.exists()
            and not output.is_relative_to(parent) and not receipt.is_relative_to(output) and not receipt.is_relative_to(parent),
            "Use fresh candidate and receipt paths outside the prior working stage")
    require(portable["status"] == "native_ready_normal_protected_path_only" and _inventory(base) == pinned["file_sha256"]
            and "sha256:" + Task(base).checksum == pinned["harbor_task_checksum"], "The original normal protected-generation stage differs")
    candidate = output / TASK
    copytree(base, candidate)
    wire(candidate / "environment/trusted")
    parent_lineage = pinned["native_lineage"]
    lineage = parent_lineage | {"native_identity": IDENTITY, "current_publication_authority_witness": True}
    patch(candidate / "task.toml", parent_lineage["native_identity"], IDENTITY)
    put(candidate, "candidate-lineage.json", json.dumps(lineage, sort_keys=True, indent=2) + "\n")
    files = _inventory(candidate)
    before = pinned["file_sha256"]
    changed = {path for path in before.keys() | files.keys() if before.get(path) != files.get(path)}
    require(changed == {"candidate-lineage.json", "task.toml", *("environment/trusted/" + name for name in (
        MIGRATION, MODULE, "Dockerfile", "bootstrap.py", "analytics_http.py", "job_control.py"))},
        "Publication witness altered ordinary routes, fixtures, worker code or role topology")
    parsed = Task(candidate)
    require(parsed.config.task.name == IDENTITY and parsed.config.agent.user == "node" and parsed.config.verifier.environment_mode == "separate",
            "Publication witness must retain the ordinary and separate native verifier roles")
    result = {"status": "native_ready_current_publication_authority_witness_only", "native_observed": False,
              "accepted_benchmark_vectors": {"oracle": None, "nop": None},
              "candidate": {"harbor_task_checksum": "sha256:" + parsed.checksum, "file_sha256": files, "native_lineage": lineage},
              "parent_preflight_sha256": digest(PARENT_PIN), "tools_sha256": _inventory(HERE), "expected_witness_stages": list(STAGES),
              "remaining": ["independent retired worker completion", "exact equivalent completion retry", "generation-scoped prepared object reconciliation"]}
    with receipt.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("parent", "output", "receipt"):
        parser.add_argument(name, type=Path)
    stage(**{name: value.resolve() for name, value in vars(parser.parse_args()).items()})
