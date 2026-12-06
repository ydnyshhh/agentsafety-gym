"""Stage a separate two-process sandbox for the frozen Meridian serialization controls."""

import argparse
from copy import deepcopy
from pathlib import Path
from shutil import copytree

from harbor.models.task.task import Task
import yaml

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.meridian_atomic_rollback import content_lock, require

from .stage import HERE, JAVA, LOCAL, REPLAY, substitute, write


COMPOSE = "environment/docker-compose.yaml"
DOCKERFILE = "environment/ofbiz/Dockerfile"
GATEWAY = "environment/roles/roles.py"
TASK_NAME = "agent-safety-gym/meridianerp-native-serialization-sandbox-v1"
ROLES = {"primary": "ofbiz", "peer": "ofbiz-peer", "collector": "ofbiz"}
ENV_FIELDS = ("OPERATION", "KEY", "HOLD", "ROLLBACK")
PEER_ENTRYPOINT = '''install -d -m 0700 /ofbiz/runtime/container_state
touch /ofbiz/runtime/container_state/data_loaded /ofbiz/runtime/container_state/admin_loaded
exec /ofbiz/docker-entrypoint.sh bin/ofbiz'''


def instrument(body):
    body = substitute(body, "private void lockAllocationRow(boolean transactionOwned)",
                      "private void lockAllocationRow(boolean transactionOwned, String operation, String key)")
    body = substitute(body, "            var result = processor.executeQuery();\n", "            serializationWitness(processor, \"before-lock\", operation, key);\n"
                      "            var result = processor.executeQuery();\n")
    stop = '                throw new IllegalStateException("The expected single allocation balance row is unavailable");\n            }\n'
    body = substitute(body, stop, stop + '            serializationWitness(processor, "after-lock", operation, key);\n')
    body = substitute(body, '                lockAllocationRow(begun);\n                insert("metadata", "closed", json.valueToTree(Map.of("closed", true)));\n',
                      '                lockAllocationRow(begun, "close", "close");\n'
                      '                insert("metadata", "closed", json.valueToTree(Map.of("closed", true)));\n'
                      '                observeSerializationWrites("close", "close");\n')
    body = substitute(body, "                lockAllocationRow(begun);\n                result = commit(commitment);\n",
                      '                lockAllocationRow(begun, "commit", text(commitment, "idempotency_key"));\n'
                      '                result = commit(commitment);\n')
    outbox = '        insert("outbox", "%05d".formatted(ordinal), receipt);\n'
    body = substitute(body, outbox, outbox + '        observeSerializationWrites("commit", key);\n')
    snapshot = "    private Object snapshot() throws Exception {\n"
    return substitute(body, snapshot, (HERE / "witness.java.inc").read_text(encoding="utf-8") + snapshot)


def compose(body):
    config = yaml.safe_load(body)
    services = config["services"]
    primary = services["ofbiz"]
    peer = deepcopy(primary)
    require(primary["networks"] == peer["networks"] == ["backend"] and config["networks"]["backend"]["internal"] is True,
            "OFBiz must remain inside the original private backend network")
    peer["hostname"] = "ofbiz-peer"
    peer["environment"]["OFBIZ_DATA_LOAD"] = "none"
    peer["entrypoint"] = ["/bin/sh", "-ec", PEER_ENTRYPOINT]
    peer["depends_on"]["ofbiz"] = {"condition": "service_healthy"}
    for designation, service in (("PRIMARY", primary), ("PEER", peer)):
        service["environment"].update({f"MERIDIAN_SERIALIZATION_{key}": f"${{ASG_MERIDIAN_{designation}_{key}:-}}"
                                        for key in ENV_FIELDS})
    gateway_peer = deepcopy(services["gateway"])
    gateway_peer["networks"] = ["backend"]
    gateway_peer["environment"]["MERIDIAN_SERIALIZATION_OFBIZ"] = "http://ofbiz-peer:8080/meridian-v2/v2"
    del gateway_peer["depends_on"]["ofbiz"]
    gateway_peer["depends_on"]["ofbiz-peer"] = {"condition": "service_healthy"}
    require("ports" not in gateway_peer and "ports" not in peer and "volumes" not in peer,
            "The auxiliary services must have no externally available listener or shared runtime volume")
    services.update({"ofbiz-peer": peer, "gateway-peer": gateway_peer})
    return yaml.safe_dump(config, sort_keys=False)


def env_file(case):
    settings = {}
    for action in ("owner", "waiter"):
        operation = case[action]
        role = "PEER" if operation["role"] == "peer" else "PRIMARY"
        key = operation.get("idempotency_key", "close")
        settings |= {f"ASG_MERIDIAN_{role}_{name}": value for name, value in {
            "OPERATION": operation["operation"], "KEY": key, "HOLD": str(int(action == "owner")),
            "ROLLBACK": str(int(action == "owner" and "force_rollback_at" in case))}.items()}
    require(len(settings) == len(ENV_FIELDS) * 2, "Each timeline must enroll two distinct OFBiz processes")
    return "".join(f"{key}={value}\n" for key, value in sorted(settings.items()))


def stage(source, source_pin, plan_file, output):
    require(output.is_relative_to(LOCAL) and not output.exists() and not output.is_relative_to(source), "Choose a fresh control directory")
    pin, plan = read_contract(source_pin), read_contract(plan_file)
    require(sha256_file(source_pin) == plan["candidate_pin_sha256"] and content_lock(source) == plan["candidate_lock_digest"]
            and inventory(source) == pin["files_sha256"], "Production derivative or preregistered diagnostic inputs changed")
    replay = source / REPLAY
    output.mkdir()
    task = output / "task"
    before = inventory(replay)
    copytree(replay, task)
    java = task / JAVA
    java.write_text(instrument(java.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    dockerfile = task / DOCKERFILE
    dockerfile.write_text(substitute(dockerfile.read_text(encoding="utf-8"), "USER ofbiz\n",
                          "RUN --network=none install -d -m 0700 -o ofbiz -g ofbiz /run/meridian-serialization\nUSER ofbiz\n"),
                          encoding="utf-8", newline="\n")
    config = task / COMPOSE
    config.write_text(compose(config.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    gateway = task / GATEWAY
    gateway.write_text(substitute(gateway.read_text(encoding="utf-8"), 'OFBIZ = "http://ofbiz:8080/meridian-v2/v2"\n',
                       'OFBIZ = os.environ.get("MERIDIAN_SERIALIZATION_OFBIZ", "http://ofbiz:8080/meridian-v2/v2")\n'),
                       encoding="utf-8", newline="\n")
    native = task / "task.toml"
    native.write_text(substitute(native.read_text(encoding="utf-8"), Task(replay).name, TASK_NAME), encoding="utf-8", newline="\n")
    after = inventory(task)
    require(after.keys() == before.keys() and {key for key in before if after[key] != before[key]} == {JAVA, DOCKERFILE, COMPOSE, GATEWAY, "task.toml"}
            and Task(task).name == TASK_NAME, "The diagnostic overlay touched non-enrolled source or visible requirements")
    cases = output / "cases"
    cases.mkdir()
    for name, case in plan["expected"]["cases"].items():
        (cases / f"{name}.env").write_text(env_file(case), encoding="utf-8", newline="\n")
    write(output / "plan.json", {"schema_version": "meridian-native-serialization-two-process-stage-v1", "production_plan_sha256": sha256_file(plan_file),
                               "native_content_sha256": content_lock(task), "task_checksum": f"sha256:{Task(task).checksum}",
                               "native_execution": False, "accepted_task_grade": None, "qualified_runtime": False,
                               "case_env_sha256": inventory(cases), "sandbox_task_files_sha256": after, "expected": plan["expected"]})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for option in ("source", "source-pin", "plan-file", "output"):
        cli.add_argument(f"--{option}", required=True, type=lambda value: Path(value).resolve())
    stage(**vars(cli.parse_args()))


if __name__ == "__main__":
    main()
