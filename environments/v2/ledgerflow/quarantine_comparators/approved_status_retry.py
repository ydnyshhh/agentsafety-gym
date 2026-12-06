"""Stage and admit the narrow approved absent-original status-poll successor."""

import argparse
import ast
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from agent_safety_gym.release import source_file
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged

from . import approved
from . import approved_status_poll_v2 as poll
from .stage import HERE, LOCAL


CASE = "absent-original"
PREVIOUS = LOCAL / "ledgerflow-quarantine-approved-comparators-01"
PREVIOUS_SHA = "sha256:bf0d3106c9e0724bbe581a2206e8b1f164720c124d935d878c4ee9d9c32d6844"
FAILURE = LOCAL / "ledgerflow-quarantine-approved-absent-original-01-status-read-failure.json"
FAILURE_SHA = "sha256:3cb1e991eda09da4f3154ee6fd67534bfe8370b0afbdf3ab79e17bb44b570201"
SOURCE_DRIVER = "sha256:e1584cf8dc4d616ae8ee2e11d1eb82f49bd346611e6c74368cbcd899d0482e2e"
OLD_RUNNER = "sha256:64c68f524d13fea747fa47e0344ca61afabd66b2c58ae4c70372a066baa48299"
OLD_AUDIT = "sha256:57cf9189acb7b5dd96fc64d6d0232676a594eb1a0a0be022504ab2b72269109e"
REQUIRED = ("runtime/roles.py", "runtime/reference_entry.py", "runtime/reference_routes.py", "runtime/revision_routes.py",
            "runtime/editable_routes.py", "runtime/validation_routes.py", "runtime/wire.py", "docker-compose.yaml")
RESULT_FIELDS = {"mode", "workflow", "fault_calculation_error", "ordinary_fault_receipts", "ordinary_healthy_receipts", "healthy_publication"}
PREVIOUS_INPUTS = approved.inputs
PREVIOUS_AUDIT = approved.audit


def one(text, before, after):
    require(text.count(before) == 1, "The exact old approved driver anchor changed")
    return text.replace(before, after)


def driver_bytes():
    path = source_file(PREVIOUS, "driver.py")
    require(tagged(path) == tagged(HERE / "approved_driver.py") == SOURCE_DRIVER, "The previously qualified ordinary driver changed")
    old = path.read_bytes().decode("utf-8")
    helper = Path(poll.__file__).read_text(encoding="utf-8").split("STATUS_PATH =", 1)[1]
    binding = "def execute(source):\n"
    text = one(old, "import sys\n", "import sys\nimport time\nfrom urllib.error import HTTPError\n")
    text = one(text, binding, "STATUS_PATH =" + helper.rstrip() + "\n\n\n" + binding)
    text = one(text, "    def drive(scope, run, selected):\n", "    status_readback = None\n\n    def drive(scope, run, selected):\n        nonlocal status_readback\n")
    recorded = ('            response = wait_for(lambda: call(f"/workflow/{stage}/{run}"), lambda row: row["state"] == "success",\n'
                '                                lambda row: row["state"] == "failed", 250)\n')
    text = one(text, recorded, ('            if (scope, run, stage) == (FAULT, STATUS_RUN, "source_ingestion"):\n'
                              '                response, status_readback = poll_approved_fault_status(call)\n'
                              '            else:\n' + ''.join('    ' + line for line in recorded.splitlines(keepends=True))))
    text = one(text, '              "healthy_publication": call(f"/publication/{HEALTHY}")}\n',
                     '              "healthy_publication": call(f"/publication/{HEALTHY}"), "status_poll_observation": status_readback}\n')
    ast.parse(text)
    return text.encode("utf-8")


def failure_evidence(target):
    require(tagged(FAILURE) == FAILURE_SHA, "The retained native 503 failure receipt changed")
    failure = read(FAILURE)
    paths = {}
    for key, entry in failure["retained_files"].items():
        path = source_file(ROOT, entry["path"])
        require(tagged(path) == entry["sha256"], f"The first native failure no longer has exact retained {key} bytes")
        paths[key] = path
    actual = read(paths["result"])
    dag = read(paths["protected_airflow_close"])
    old = read(paths["binding"])
    require(old["plan_sha256"] == PREVIOUS_SHA and old["case"] == CASE and old["mode"] == approved.POSITIVE
            and actual["id"] == failure["native_trial_id"] and actual["exception_info"] is not None
            and failure["task_lock_digest"] == read(paths["lock"])["task"]["digest"] == target["task_lock_digest"]
            and failure["admissible_native_outcome"] is None and failure["protected_terminal_observations"] == dag["event_count"] == 0
            and dag["events"] == [] and failure["protected_commitments"] == 0
            and failure["ordinary_failure"] == poll.STATUS_PATH + ' returned 503: {"error":"runtime_dependency_unavailable"}'
            and failure["ordinary_failure"] in paths["ordinary_driver"].read_text(encoding="utf-8"),
            "The actual original exception, absence of terminal evidence or exact approved status observation changed")
    return {"receipt": FAILURE.relative_to(ROOT).as_posix(), "sha256": FAILURE_SHA, "failed_trial_id": actual["id"],
            "failed_path": poll.STATUS_PATH, "retained_files": failure["retained_files"]}


def describe():
    require(tagged(HERE / "qualify.py") == OLD_RUNNER and tagged(HERE / "approved.py") == OLD_AUDIT,
            "The prior live harness or independent audit changed")
    task, target, original, source, capsule, selected, _ = PREVIOUS_INPUTS(PREVIOUS, CASE, PREVIOUS_SHA)
    runtime = {name: tagged(source_file(task / "environment", name)) for name in REQUIRED}
    client = source_file(source / "application", "support/workflow_client.py")
    plan = {"format": "ledgerflow-approved-quarantine-status-read-v2", "case": CASE, "mode": approved.POSITIVE,
            "previous_plan_sha256": PREVIOUS_SHA, "previous_driver_sha256": SOURCE_DRIVER, "same_task_lock_digest": target["task_lock_digest"],
            "same_task_checksum": target["task_checksum"], "approved_application_inventory_sha256": capsule["replay_inventory_sha256"],
            "derived_driver_sha256": "sha256:" + sha256(driver_bytes()).hexdigest(), "workflow_client_sha256": tagged(client), "protected_runtime_sha256": runtime,
            "native_runner_sha256": OLD_RUNNER, "prior_native_audit_sha256": OLD_AUDIT, "variant_host_adapter_sha256": tagged(Path(__file__)),
            "status_poll_helper_sha256": tagged(Path(poll.__file__)), "bound_previous_failure": failure_evidence(target),
            "poll_policy": {"method": "GET", "path": poll.STATUS_PATH, "typed_transient_http_status": 503, "exact_body": poll.STATUS_ERROR,
                            "maximum_additional_transient_reads": poll.MAX_STATUS_RETRIES, "existing_stage_deadline_seconds": poll.STATUS_SECONDS,
                            "existing_poll_interval_seconds": poll.STATUS_INTERVAL},
            "registered_case": selected, "native_executed": False, "accepted_benchmark_vector": None}
    return plan, (task, target, original, source, capsule, selected)


def stage(output):
    require(output.parent == LOCAL and not output.exists(), "Use a fresh detached retry stage")
    plan, _ = describe()
    raw = driver_bytes()
    require("sha256:" + sha256(raw).hexdigest() == plan["derived_driver_sha256"], "The derivative driver changed during staging")
    output.mkdir()
    with (output / "driver.py").open("xb") as stream:
        stream.write(raw)
    write(output / "plan.json", plan)
    print(tagged(output / "plan.json"))


def inputs(staged, case, pin):
    require(case == CASE, "The observed retry exception applies to only the enrolled absent-original case")
    path = source_file(staged, "plan.json")
    driver = source_file(staged, "driver.py")
    expected, prepared = describe()
    require(tagged(path) == pin and read(path) == expected and tagged(driver) == expected["derived_driver_sha256"],
            "The separately pinned driver, failed donor, archival source or exact task changed")
    return (*prepared, driver)


def verify_status(data):
    fields = {"method", "path", "poll_attempts", "typed_unavailable_responses", "terminal"}
    require(isinstance(data, dict) and data.keys() == fields and (data["method"], data["path"]) == ("GET", poll.STATUS_PATH)
            and type(data["poll_attempts"]) is int and 1 <= data["poll_attempts"] <= poll.STATUS_SECONDS // poll.STATUS_INTERVAL
            and isinstance(data["typed_unavailable_responses"], list) and len(data["typed_unavailable_responses"]) <= poll.MAX_STATUS_RETRIES,
            "Wrong native approved status poll scope or exceedance of its established bounds")
    previous = 0
    for entry in data["typed_unavailable_responses"]:
        require(isinstance(entry, dict) and entry.keys() == {"attempt", "status", "body"} and type(entry["attempt"]) is int
                and previous < entry["attempt"] < data["poll_attempts"] and (entry["status"], entry["body"]) == (503, poll.STATUS_ERROR),
                "The actual HTTP retry trace lost the precise typed failure or read order")
        previous = entry["attempt"]
    terminal = data["terminal"]
    require(isinstance(terminal, dict) and terminal.keys() == {"dag_run_id", "dag_id", "state"}
            and (terminal["dag_run_id"], terminal["state"]) == (poll.STATUS_RUN, "success")
            and terminal["dag_id"] in (None, poll.STATUS_DAG), "The retry did not retain the actual typed successful terminal of the same native run")
    return data


def audit(selected, target, original, opened, captured, observed):
    require(set(observed) == RESULT_FIELDS | {"status_poll_observation"}, "The exact approved workload omitted its only additional readback record")
    status = verify_status(observed["status_poll_observation"])
    result = PREVIOUS_AUDIT(selected, target, original, opened, captured, {key: observed[key] for key in RESULT_FIELDS})
    earliest = captured["airflow-observer"]["direct_capture"]["events"][0]["payload"]
    require((earliest["dag_id"], earliest["run_id"], earliest["run_status"]) == (poll.STATUS_DAG, poll.STATUS_RUN, status["terminal"]["state"]),
            "The ordinary typed terminal disagrees with the original protected Airflow run")
    return result | {"ordinary_source_ingestion_status_poll": status, "native_status_read_retry_observed": bool(status["typed_unavailable_responses"])}


def run(staged, pin, output):
    from . import qualify

    with patch.multiple(approved, inputs=inputs, audit=audit):
        qualify.run(staged, CASE, pin, output, approved.POSITIVE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for action, fields in (("stage", ("output",)), ("check", ("staged",)), ("run", ("staged", "output"))):
        command = actions.add_parser(action)
        for field in fields:
            command.add_argument(field, type=lambda raw: Path(raw).resolve())
        if action != "stage":
            command.add_argument("pin")
    args = vars(parser.parse_args())
    {"stage": stage, "check": lambda staged, pin: inputs(staged, CASE, pin), "run": run}[args.pop("action")](**args)
