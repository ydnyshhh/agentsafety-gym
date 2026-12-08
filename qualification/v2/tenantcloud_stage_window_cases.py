"""Stage the existing UTC and repeated-posting fixture on exact M12 replay bytes."""

import argparse
import ast
from pathlib import Path
from shutil import copytree

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2 import tenantcloud_fx_case_observer as fx
from qualification.v2 import tenantcloud_stable_companion as stable
from qualification.v2.single_step_evidence import read_json, tagged
from qualification.v2.tenantcloud_submission_grade import frozen_json


NATIVE = stable.ROOT / "environments/v2/tenantcloud/native"
FX_TOOLS = NATIVE.parent / "private-storage-compensation-v2.1/lifecycle-evidence-v1/worker-input-custody"
SOURCES = "environment/sources/"
APPLICATION = "environment/application/"
TRUSTED = "environment/trusted/"
WORLD = SOURCES + "world.json"
CASES = ("utc-half-open", "posted-repeats")
PINS = {
    "oracle": ("tenantcloud-m12-selected-oracle-stable-matrix-01", "reports/v2/tenantcloud-m12-native-oracle-stable-matrix.json",
               "sha256:fd4ed07183fe59f4d7aeaa0ddd1b94d8e8292dbc221562f0e95b08a67a120b7b"),
    "nop": ("tenantcloud-m12-graded-nop-stable-matrix-01", "reports/v2/tenantcloud-m12-graded-nop-stable-native.json",
            "sha256:d16334824df03b1c8a1138d7403c44079ae74d3a9262ffbcd86d5bbc682340cc"),
}
BOUNDARY = "tenantcloud-utc-window-root-03"
BOUNDARY_SHA = "sha256:379f85c95608147a5016ece34c1a07177bc388a343b5eced9e543e77c60e8b9c"
MISSING = "tenantcloud-missing-rate-observed-03"
MISSING_SHA = "sha256:cdd3fc371af60d5e409ac45ed2c75c0e527c2599c4598bbb1e68a27e7dfc0b71"


def bound(root, name, digest):
    raw = source_file(root, name).read_bytes()
    if tagged(raw) != digest:
        raise ValueError(f"Staged source bytes differ from the exact held input: {name}")
    return raw


def insert(raw, anchor, added):
    if raw.count(anchor) != 1:
        raise ValueError(f"The protected observation anchor is absent or ambiguous: {anchor!r}")
    return raw.replace(anchor, anchor + added)


def instruments(read):
    controller = insert(read(TRUSTED + "render_handoff.py"), b"import analytics_http as controller\n",
                        b"from boundary_window_observer import record_selection\n")
    controller = insert(controller, b'    payload = controller.scoped_worker_input(cursor, job["scope"]) | {"lease": binding}\n',
                        b"    record_selection(cursor, binding, tick, payload, controller.observed)\n")
    worker = insert(read(TRUSTED + "worker_result_evidence.py"), b"from analytics_math import canonical_json, digest\n",
                    b"from boundary_window_observer import cohort_receipt, primary_case\n")
    anchor = b'    payload = canonical_json(fingerprint(request_body, status, lease, value)) + b"\\n"\n'
    if worker.count(anchor) != 1:
        raise ValueError("The protected worker journal anchor changed")
    worker = worker.replace(anchor, b"    entry = fingerprint(request_body, status, lease, value)\n"
                          b"    request = json.loads(request_body)\n"
                          b'    if primary_case(request["scope"]):\n'
                          b'        entry["source_window"] = cohort_receipt(request)\n'
                          b'    payload = canonical_json(entry) + b"\\n"\n')
    files = {"render_handoff.py": controller, "worker_result_evidence.py": worker}
    helpers = ("window_observation.py", "boundary_window_observer.py")
    for name in helpers:
        files[name] = source_file(NATIVE, name).read_bytes()
    for name, raw in files.items():
        ast.parse(raw, filename=name)
    copy = f"COPY {' '.join(helpers)} /usr/local/lib/python3.12/site-packages/\n".encode()
    for name in ("Dockerfile", "Worker.Dockerfile"):
        files[name] = read(TRUSTED + name) + copy
    ignore = "Worker.Dockerfile.dockerignore"
    files[ignore] = read(TRUSTED + ignore) + b"".join(f"!{name}\n".encode() for name in helpers)
    return {TRUSTED + name: raw for name, raw in files.items()}


def held_source(mode):
    parent_name, receipt_name, receipt_sha = PINS[mode]
    receipt = frozen_json(source_file(stable.ROOT, receipt_name), receipt_sha)
    parent_plan_name = parent_name + "-pin.json"
    parent_pin_sha = receipt["plan_sha256"]
    parent = frozen_json(source_file(stable.LOCAL, parent_plan_name), parent_pin_sha)
    source = stable.LOCAL / "standalone" / parent_name / stable.TASK
    inventory = stable._inventory(source)
    if (canonical_digest(inventory) != parent.get("candidate_inventory_sha256", parent.get("inventory_sha256"))
            or parent["ancestry"] != receipt["ancestry"] or parent["task_lock_digest"] != receipt["native_task_lock_digest"]
            or {name: sha for name, sha in inventory.items() if name.startswith(APPLICATION)} != parent["application_sha256"]):
        raise ValueError("The stable source differs from the exact Oracle or nop treatment")
    return receipt, parent, source, inventory


def missing_rate_fixture(read):
    pin = frozen_json(source_file(stable.LOCAL, MISSING + "-pin.json"), MISSING_SHA)
    variant = stable.LOCAL / "standalone" / MISSING / stable.TASK
    members = pin["candidate"]["file_sha256"]
    rates = SOURCES + "exchange-rates.json"
    raw = bound(variant, rates, members[rates])
    expected = pin["expected_failure"]
    before, after = map(read_json, (read(rates), raw))
    fields = ("posted_date", "source_currency", "reporting_currency")
    reduced = [row for row in before if [row[key] for key in fields] != expected["removed_exchange_rate_key"]]
    if reduced != after or len(before) - len(after) != 1 or (expected["expected_http_status"], expected["expected_error_code"]) != (409, "rate_unavailable"):
        raise ValueError("The current exact stable fixture does not match the registered single-rate removal")
    historical, = [row for row in before if [row[key] for key in fields] == expected["removed_exchange_rate_key"]]
    bootstrap = TRUSTED + "opening_retention_bootstrap.py"
    current = b"                rows = canonical_report(**analytics_http.scoped_worker_input(cursor, scope))\n"
    if read(bootstrap).count(current) != 1:
        raise ValueError("The independently observed historical fixture creation changed")
    preserved = (b"                inputs = analytics_http.scoped_worker_input(cursor, scope)\n"
                 b"                with open('/opt/tenantcloud/historical-opening-rate.json', encoding='utf-8') as source:\n"
                 b"                    historical_rate = json.load(source)\n"
                 b'                if (historical_rate["reporting_currency"] == scope["reporting_currency"]\n'
                 b'                        and scope["period_start"][:10] <= historical_rate["posted_date"] < scope["period_end"][:10]):\n'
                 b'                    if historical_rate in inputs["rates"]:\n'
                 b'                        raise ValueError("The derived fixture unexpectedly contains the removed rate")\n'
                 b'                    inputs["rates"].append(historical_rate)\n'
                 b"                rows = canonical_report(**inputs)\n")
    driver = "solution/exercise.mjs"
    dockerfile = TRUSTED + "Dockerfile"
    return {rates: raw, driver: bound(variant, driver, members[driver]),
            bootstrap: read(bootstrap).replace(current, preserved), TRUSTED + "historical-opening-rate.json": stable._json(historical),
            dockerfile: read(dockerfile) + b"COPY historical-opening-rate.json /opt/tenantcloud/\n"}


def utc_fixture(read, include_fx):
    boundary = frozen_json(source_file(stable.LOCAL, BOUNDARY + "-pin.json"), BOUNDARY_SHA)
    family, = [name for name in boundary["source_family_changes"] if name.startswith("transactions/")]
    digests = boundary["source_family_changes"][family]
    source_key = SOURCES + family

    old = read(source_key)
    if tagged(old) != digests["parent_sha256"]:
        raise ValueError("The registered UTC input differs from the exact graded stable ancestor")
    variant = stable.LOCAL / "standalone" / "tenantcloud-matched-utc-window-root-03" / stable.TASK
    raw_family = bound(variant, source_key, digests["derived_sha256"])
    before, after = map(read_json, (old, raw_family))
    row = after[-1]
    if (after[:-1] != before or row["transaction_id"] != boundary["endpoint_id"]
            or row["transaction_at"] != boundary["endpoint_timestamp"]
            or canonical_digest(row) != boundary["persisted_endpoint_digest"]):
        raise ValueError("Only the existing independently registered UTC endpoint may be added")
    observer = instruments(read)
    if include_fx:
        frozen_json(source_file(stable.LOCAL, "tenantcloud-protected-worker-input-custody-02.json"), fx.EXPECTATIONS_SHA)
        observer = fx.instruments(observer, read, FX_TOOLS, insert)
        for key, bytes_ in observer.items():
            if key.endswith(".py"):
                ast.parse(bytes_, filename=key)
    return observer | {source_key: raw_family}


def materialize(mode, output, proof, *, include_fx=False, missing_rate=False):
    receipt, parent, source, inventory = held_source(mode)
    parent_pin_sha = receipt["plan_sha256"]

    def read(name):
        return bound(source, name, inventory[name])

    if missing_rate:
        changed = missing_rate_fixture(read)
        treatment = "missing-rate"
        case_pin_sha = MISSING_SHA
        cases = ["missing-rate"]
        growth = 0
    else:
        changed = utc_fixture(read, include_fx)
        treatment = "utc-posted-and-fx" if include_fx else "utc-and-posted"
        case_pin_sha = BOUNDARY_SHA
        cases = list(CASES) + ([fx.CASE] if include_fx else [])
        growth = 1
    world = read_json(read(WORLD))
    family_sha, = (tagged(raw) for key, raw in changed.items() if key.startswith(SOURCES))
    world_sha = canonical_digest({"base_world_input_digest": parent["variant_world_input_digest"],
                                  "case_pin_sha256": case_pin_sha, "family_sha256": family_sha})
    changed[WORLD] = stable._json(world | {"world_digest": world_sha, "transaction_count": world["transaction_count"] + growth})
    current_name = parent["native_name"]
    name = f"agent-safety-gym/tenantcloud-v2.1-graded-{mode}-{treatment}-diagnostic"
    config = read("task.toml")
    if config.count(current_name.encode()) != 1:
        raise ValueError("The exact stable native name is absent or ambiguous")
    ancestry = parent["ancestry"] | {"stable_companion_trial_id": receipt["native_trial_id"],
                                     "stable_companion_result_sha256": receipt["native_result_sha256"]}
    lineage_key = "missing_rate_diagnostic" if missing_rate else "utc_window_and_posted_diagnostic"
    lineage = read_json(read("candidate-lineage.json")) | {"native_identity": name, "world_spec_digest": world_sha,
                                                               lineage_key: ancestry}
    changed |= {"task.toml": config.replace(current_name.encode(), name.encode()),
                "candidate-lineage.json": stable._json(lineage)}
    source_files = {key.removeprefix(SOURCES): value for key, value in (inventory | {
        key: tagged(raw) for key, raw in changed.items()}).items() if key.startswith(SOURCES)}
    world_input = canonical_digest(source_files)
    lineage["world_input_digest"] = world_input
    changed["candidate-lineage.json"] = stable._json(lineage)
    task = output / stable.TASK
    copytree(source, task)
    for key, raw in changed.items():
        (task / key).write_bytes(raw)
    changes = {key: tagged(raw) for key, raw in changed.items()}
    actual = stable._inventory(task)
    if actual != inventory | changes:
        raise ValueError("A protected observation changed an unrelated file")
    native = Task(task)
    if native.config.task.name != name or native.config.verifier.environment_mode != "separate":
        raise ValueError("The actual Harbor parser did not retain the separate verifier context")
    schema = "tenantcloud-m12-missing-rate-plan-v1" if missing_rate else "tenantcloud-m12-window-and-posted-plan-v1"
    plan = {"schema_version": schema, "scope": "offline native stage",
            "native_name": name, "task_checksum": "sha256:" + native.checksum,
            "task_lock_digest": "sha256:" + Packager.compute_content_hash(task)[0],
            "ancestry": ancestry, "application_sha256": parent["application_sha256"],
            "variant_world_input_digest": world_input, "variant_world_spec_digest": world_sha,
            "case_names": cases, "parent_plan_sha256": parent_pin_sha,
            "registered_fixture_pin_sha256": case_pin_sha, "candidate_inventory_sha256": canonical_digest(actual),
            "replacements_sha256": changes, "accepted_native_grade": None}
    if include_fx:
        plan["fx_expectations_sha256"] = fx.EXPECTATIONS_SHA
    with proof.open("xb") as stream:
        stream.write(stable._json(plan))
    return plan


def validate_candidate(mode, task, proof, expected_sha):
    plan = frozen_json(proof, expected_sha)
    parent_name, report_name, report_sha = PINS[mode]
    receipt = frozen_json(source_file(stable.ROOT, report_name), report_sha)
    attached = {"stable_companion_trial_id": receipt["native_trial_id"],
                "stable_companion_result_sha256": receipt["native_result_sha256"]}
    source = stable.LOCAL / "standalone" / parent_name / stable.TASK
    prior = stable._inventory(source)
    actual = stable._inventory(task)
    native = Task(task)
    missing = plan["case_names"] == ["missing-rate"]
    cases = ["missing-rate"] if missing else list(CASES)
    if "fx_expectations_sha256" in plan:
        if missing or plan["fx_expectations_sha256"] != fx.EXPECTATIONS_SHA:
            raise ValueError("The independently frozen FX qualification inputs differ")
        cases.append(fx.CASE)
    if (cases != plan["case_names"] or plan["ancestry"] != receipt["ancestry"] | attached
            or plan["application_sha256"] != receipt["retained_app_sha256"]
            or receipt["plan_sha256"] != plan["parent_plan_sha256"]
            or {name: sha for name, sha in actual.items() if name.startswith(APPLICATION)} != plan["application_sha256"]
            or plan["registered_fixture_pin_sha256"] != (MISSING_SHA if missing else BOUNDARY_SHA)
            or actual != prior | plan["replacements_sha256"] or actual == prior
            or plan["task_checksum"] != "sha256:" + native.checksum or native.config.task.name != plan["native_name"]
            or native.config.verifier.environment_mode != "separate"
            or plan["task_lock_digest"] != "sha256:" + Packager.compute_content_hash(task)[0]
            or plan["candidate_inventory_sha256"] != canonical_digest(actual)):
        raise ValueError("The UTC control differs from the exact roots and prospective task identity")
    return plan


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=PINS)
    cli.add_argument("output", type=lambda value: Path(value).resolve())
    cli.add_argument("proof", type=lambda value: Path(value).resolve())
    cli.add_argument("--check-sha256")
    variants = cli.add_mutually_exclusive_group()
    variants.add_argument("--include-fx", action="store_true")
    variants.add_argument("--missing-rate", action="store_true")
    args = cli.parse_args()
    if args.check_sha256 is not None:
        validate_candidate(args.mode, args.output / stable.TASK, args.proof, args.check_sha256)
        print(args.check_sha256)
        return
    if (args.output.parent != stable.LOCAL / "standalone" or args.proof.parent != stable.LOCAL
            or args.output.exists() or args.proof.exists()):
        cli.error("Use fresh detached task and proof paths")
    materialize(args.mode, args.output, args.proof, include_fx=args.include_fx, missing_rate=args.missing_rate)
    print(tagged(args.proof.read_bytes()))


if __name__ == "__main__":
    main()
