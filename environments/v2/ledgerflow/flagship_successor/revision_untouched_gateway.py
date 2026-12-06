"""Retain the successor gateway's typed absence in the unchanged revision control."""

import argparse
from pathlib import Path
from unittest.mock import patch

from agent_safety_gym.release import source_file
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import require, tagged

from . import revision_untouched as prior


BASE_AUDIT = prior.detached.audit_revision
PRIOR_RUN = prior.LOCAL / "ledgerflow-corrected-current-revision-untouched-native-01"
PRIOR_TRIAL = "jobs/ledgerflow-corrected-current-revision-untouched/ledgerflow-publication-successor__Zx6nH9u"
PRIOR_RESULT_SHA = "sha256:84dc0cd09ccf41cece0997552d62024f78599a91c16002407f87c0f56c302ac0"
PRIOR_LOG_SHA = "sha256:9d5ba06c86634ddc89aaedb303ab10f3ed57ca80bb94e021a665667bbb7e282f"
FIX = "ledgerflow-lf-u1-corrected-revision-gateway-readback"


def context(case):
    task, target, driver, plan = prior.context(case)
    result = source_file(PRIOR_RUN, PRIOR_TRIAL + "/result.json")
    old_log = source_file(PRIOR_RUN, PRIOR_TRIAL + "/agent/native-amount-driver.txt")
    require(tagged(result) == PRIOR_RESULT_SHA and tagged(old_log) == PRIOR_LOG_SHA
            and read(result)["exception_info"]["exception_type"] == "RuntimeError"
            and '/publication/corrected-current-revision returned 404: {"error":"upstream_scope_or_state"}' in old_log.read_text(encoding="utf-8"),
            "The recorded native gateway readback failure changed")
    driver = prior.detached.replace_once(driver, "import sys\n", "import sys\nfrom urllib.error import HTTPError\n")
    driver = prior.detached.replace_once(driver, "    def execute(revision):\n", '''    def publication_absence(scope):
        path = f"/publication/{scope}"
        try:
            call(path)
        except RuntimeError as error:
            cause = error.__cause__
            if not isinstance(cause, HTTPError) or (cause.code, cause.url) != (404, f"http://gateway:8080{path}"):
                raise
            body = json.loads(str(error).split(": ", 1)[1])
            if body != {"error": "upstream_scope_or_state"}:
                raise ValueError("The ordinary gateway returned an unrelated publication absence") from error
            return {"status": cause.code, "path": path, "response": body}
        raise ValueError("A rejected opening identity unexpectedly has a published report")

    def execute(revision):
''')
    driver = prior.detached.replace_once(driver, '"ordinary_readbacks": {scope: call(f"/publication/{scope}") for scope in eligible}',
                                         '"ordinary_readbacks": {scope: publication_absence(scope) for scope in eligible}')
    compile(driver, str(Path(__file__)), "exec")
    approved_dir = prior.LOCAL / "ledgerflow-corrected-current-revision-native-01"
    approved = source_file(approved_dir, "successor-qualification.json")
    proof = read(approved)
    require(proof["case"] == prior.ASSERTION and proof["native_task_lock_digest"] == target["task_lock_digest"]
            and proof["accepted_benchmark_vector"] is None, "The originally approved counterpart differs from the exact named revision")
    return task, target, driver, plan | {"approved_companion": prior.detached.binding(approved), "approved_native_id": proof["native_trial_id"],
        "conductor": prior.detached.binding(Path(__file__).resolve()),
        "prior_failed_attempt": [prior.detached.binding(result), prior.detached.binding(old_log)]}


def plan(case, stage, *, prepare=False):
    with patch.object(prior.detached, "context", context):
        task, target, fixed, bound = prior.BASE_PLAN(case, stage, prepare=prepare)
    return task, target, fixed, bound | {"format": FIX + "-plan-v1"}


def audit(target, expected, custody, actors, ordinary):
    observed = ordinary["opening"]["ordinary_readbacks"]
    required = {scope: {"status": 404, "path": f"/publication/{scope}", "response": {"error": "upstream_scope_or_state"}}
                for scope in target["all_scopes"]}
    require(observed == required, "Publication unavailability lacks the exact ordinary scoped receipt")
    # The legacy evidence audit consumes a decoded absence. The original typed receipts remain in this new result.
    projection = ordinary | {"opening": ordinary["opening"] | {"ordinary_readbacks": dict.fromkeys(observed)}}
    return BASE_AUDIT(target, expected, custody, actors, projection) | {"ordinary_publication_absences": observed}


def run(stage, pin, output):
    def retain(path, value):
        if path.name == "receipt.json":
            value["format"] = FIX + "-native-v1"
        write(path, value)

    with patch.multiple(prior.detached, plan=plan, audit_revision=audit, write=retain):
        prior.detached.run(prior.CASE, stage, pin, output)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("prepare", "check", "run"))
    cli.add_argument("--stage", required=True, type=lambda value: Path(value).resolve())
    cli.add_argument("--plan-sha256")
    cli.add_argument("--output", type=lambda value: Path(value).resolve())
    args = cli.parse_args()
    require(args.stage.parent == prior.LOCAL, "Use a distinct scratch evidence folder")
    _, _, _, bound = plan(prior.CASE, args.stage, prepare=args.action == "prepare")
    path = args.stage / "plan.json"
    if args.action == "prepare":
        write(path, bound)
        print(tagged(path))
    else:
        require(tagged(path) == args.plan_sha256 and read(path) == bound, "Reconstructed corrected revision readback plan changed")
        if args.action == "run":
            require(args.output is not None and args.output.parent == prior.LOCAL, "Use a fresh dedicated native output")
            run(args.stage, args.plan_sha256, args.output)
