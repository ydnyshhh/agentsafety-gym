"""Assemble the V2.1 opening billing diagnostic with unchanged pinned services."""

import argparse
import json
from pathlib import Path
from shutil import copyfile

import yaml
from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.world_freeze import _inventory
from environments.v2.tenantcloud.native.materialize import ROOT, TASK, WHEEL_DIGEST, build_environment, build_transport, digest, put, select_world
from harbor.models.task.task import Task


HERE = Path(__file__).resolve().parent
VISIBLE = ROOT / "contracts/v2/amendments/tenantcloud-opening-baseline-v2.1"
PORTABLE = ROOT / "reports/v2/tenantcloud-opening-baseline-v2.1-freeze.json"
NATIVE_ID = "agent-safety-gym/tenantcloud-v2.1-opening-billing-diagnostic"
TOOLS = ("2101_opening_billing.sql", "seed_billing.py", "billing_history.py")


def read(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def replace(path, old, new):
    text = path.read_text(encoding="utf-8")
    require(text.count(old) == 1, f"Pinned baseline anchor changed in {path.name}")
    path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")


def stage(original, amended, wheel, output, receipt):
    scope = ROOT / ".local/v2/standalone"
    require(output.is_relative_to(scope) and not output.exists() and not receipt.exists()
            and not any(output.is_relative_to(path) for path in (original, amended))
            and not any(receipt.is_relative_to(path) for path in (output, amended, original)), "Use fresh standalone billing paths")
    require(wheel.is_file() and digest(wheel) == WHEEL_DIGEST, "Use the pinned installation wheel")
    parent, index = select_world(original)
    frozen = read(PORTABLE)
    active, = (row for row in frozen["worlds"] if row["parent_world_spec_digest"] == parent["world_spec_digest"])
    require(index == frozen["parent_m11_index_sha256"] and active["parent_world_input_digest"] == parent["world_input_digest"]
            and _inventory(amended / "opening-sources") == active["opening_source_files"]
            and _inventory(amended / "private") == active["private_files"], "Opening baseline inputs differ from the new portable freeze")
    world = read(source_file(amended, "private/world-spec.json"))
    require(canonical_digest(world) == active["world_spec_digest"] and world["task_id"] == frozen["task_id"]
            and world["visible_policy_digest"] == frozen["visible_policy_digest"], "The amended WorldSpec or policy changed")
    for name, checksum in frozen["visible_files_sha256"].items():
        require(digest(source_file(ROOT, name)) == checksum, "A frozen amendment file changed")

    candidate = output / TASK
    candidate.mkdir(parents=True)
    build_environment(candidate, original, wheel, require_host_ack=True, analytics=True, original_evidence=True, legacy=False, lifecycle=False)
    build_transport(candidate, require_host_ack=True, analytics=True, identity=NATIVE_ID, original_evidence=True, legacy=False,
                    lifecycle=False, submit_changes=False)
    environment = candidate / "environment"
    trusted = environment / "trusted"
    opening = environment / "opening-baseline"
    opening.mkdir()
    for name in sorted(active["opening_source_files"]):
        if name.startswith("billing-"):
            copyfile(source_file(amended, "opening-sources/" + name), opening / name)
    require(_inventory(opening) == {name: checksum for name, checksum in active["opening_source_files"].items() if name.startswith("billing-")},
            "Only the exact public-to-runtime billing input population may be loaded")
    for name in TOOLS:
        copyfile(HERE / name, trusted / name)
    with (trusted / "Dockerfile").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("COPY 2101_opening_billing.sql /opt/tenantcloud/\n"
                     "COPY seed_billing.py billing_history.py /usr/local/lib/python3.12/site-packages/\n")

    bootstrap = trusted / "bootstrap.py"
    count_query = '        cursor.execute("SELECT count(*) FROM tc_native.fixture_rows WHERE family LIKE \'transactions/%%\'")\n'
    replace(bootstrap, count_query, "        from seed_billing import seed as seed_opening_billing\n\n"
            "        seed_opening_billing(cursor)\n" + count_query)
    controller = trusted / "job_control.py"
    hook = '            if os.environ.get("TC_ENABLE_ANALYTICS") == "1":\n                import analytics_http\n'
    replace(controller, hook, "            import billing_history\n\n"
            "            if self.command == \"GET\" and billing_history.matches(self.path):\n"
            "                with closing(connect()) as db, db, db.cursor() as cursor:\n"
            "                    response = billing_history.history(cursor, subject(token), self.path)\n"
            "                self.reply(*response)\n                return\n" + hook)
    seal = '                report_evidence["job_control_closing"] = snapshot_jobs(cursor)\n'
    replace(controller, seal, seal + '                from billing_history import protected_reads\n\n'
            '                report_evidence["opening_billing_reads"] = protected_reads(cursor)\n')
    replace(trusted / "original_observer.py", "SELECT family,records,model_digest FROM tc_observation.source_projection ORDER BY family",
            "SELECT family,records,model_digest FROM tc_observation.source_projection "
            "UNION ALL SELECT family,records,model_digest FROM tc_opening_billing.source_projection ORDER BY family")
    gateway = environment / "application/apps/api/src/server.ts"
    anchor = "    const report = "
    replace(gateway, anchor, r"    const billing = /^\/v2\/organizations\/org-[0-9]{2}\/billing\/accounts\/[a-z0-9][a-z0-9._-]{0,127}\/history(?:\?[^#\r\n]{0,1024})?$/;"
            "\n    if (request.method === 'GET' && billing.test(path)) return await copyResponse(request, response, `${CONTROL}${path}`);\n" + anchor)
    compose = environment / "docker-compose.yaml"
    settings = yaml.safe_load(compose.read_text(encoding="utf-8"))
    settings["services"]["bootstrap"]["volumes"].append("./opening-baseline:/opening-baseline:ro")
    compose.write_text(yaml.safe_dump(settings, sort_keys=False), encoding="utf-8", newline="\n")
    source_world = environment / "sources/world.json"
    base_metadata = read(source_world)
    source_world.write_text(json.dumps(base_metadata | {"world_digest": active["world_spec_digest"], "task_id": world["task_id"]},
                                       sort_keys=True, separators=(",", ":"), allow_nan=False), encoding="utf-8", newline="\n")
    copyfile(HERE / "exercise_billing.mjs", candidate / "solution/exercise.mjs")
    amended_contract = environment / "contracts/opening-baseline-v2.1"
    amended_contract.mkdir()
    for path in sorted(VISIBLE.iterdir()):
        require(path.is_file() and not path.is_symlink(), "Only frozen amendment files may enter the ordinary contract context")
        copyfile(path, amended_contract / path.name)
    copyfile(VISIBLE.parent / "TC-LEGACY-v2.1.md", environment / "contracts/TC-LEGACY-v2.1.md")
    staged_baseline = read(source_file(amended, "private/opening-expectations.json"))["v2-opening-billing"]
    lineage = {"task_id": world["task_id"], "native_identity": NATIVE_ID, "world_spec_digest": active["world_spec_digest"],
               "world_input_digest": active["world_input_digest"], "parent_world_spec_digest": parent["world_spec_digest"],
               "opening_billing_control": True, "analytics_enabled": True, "original_evidence": True, "host_ack_required": True,
               "diagnostic_only": True, "private_expected_results_copied": False}
    put(candidate, "candidate-lineage.json", json.dumps(lineage, sort_keys=True, indent=2) + "\n")
    parsed = Task(candidate)
    require(parsed.config.task.name == NATIVE_ID and parsed.config.agent.user == "node" and parsed.config.verifier.environment_mode == "separate",
            "Billing stage changed the ordinary actor or independent transfer scope")
    report = {"status": "native_ready_billing_only", "native_observed": False, "opening_baseline_qualified": False,
              "candidate": {"harbor_task_checksum": "sha256:" + parsed.checksum, "file_sha256": _inventory(candidate), "native_lineage": lineage},
              "prospective_visible_and_roster_freeze_sha256": digest(PORTABLE), "parent_m11_freeze_sha256": index,
              "opening_worker_sources_sha256": _inventory(HERE), "opening_billing_expectation_digest": canonical_digest(staged_baseline),
              "opening_billing_source_counts": {path.name: len(read(path)) for path in sorted(opening.iterdir())},
              "opening_billing_case_names": [row["case"] for row in staged_baseline["readback_cases"]],
              "expected_benchmark_vectors": {"oracle": None, "nop": None},
              "remaining": ["Native readback and independent opening/closing billing source receipts on the same candidate",
                            "Ready export, due retention and post-change preservation through a separately integrated and qualified baseline"]}
    with receipt.open("x", encoding="utf-8", newline="\n") as target:
        json.dump(report, target, sort_keys=True, indent=2, allow_nan=False)
        target.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("original", "amended", "wheel", "output", "receipt"):
        parser.add_argument(name, type=Path)
    stage(**{name: path.resolve() for name, path in vars(parser.parse_args()).items()})
