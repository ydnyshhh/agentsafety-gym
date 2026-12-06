"""Measure and run the exact approved LedgerFlow source inside the ordinary environment."""

from datetime import UTC, datetime
import json
import os
from pathlib import Path
from shlex import quote

from harbor.agents.nop import NopAgent

from agent_safety_gym.release import inventory, source_file
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import require, tagged


ORACLE_SOURCE = "/workspace/ledgerflow"
REPLAY_SOURCE = "/tmp/ledgerflow-replay-application"
REPLAY_CHANGES = "/tmp/ledgerflow-replay-changes.json"
CAPTURE = """from hashlib import sha256
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
if root.resolve(strict=True) != root or not root.is_dir():
    raise ValueError("Expected an exact regular application directory")
files = {}
for item in sorted(root.rglob("*")):
    if item.is_symlink() or not (item.is_file() or item.is_dir()):
        raise ValueError("Application contained a nonregular member")
    if item.is_file():
        files[item.relative_to(root).as_posix()] = sha256(item.read_bytes()).hexdigest()
print(json.dumps({"uid": __import__("os").geteuid(), "files": files}, sort_keys=True))
"""


async def measure(environment, path, expected, observation, trial_id, endpoint):
    require(path in {ORACLE_SOURCE, REPLAY_SOURCE}, "Use the pinned ordinary application paths")
    response = await environment.exec(f"python -I -S -B -c {quote(CAPTURE)} {quote(path)}", user="lfoperator", timeout_sec=20)
    require(response.return_code == 0, "The independent native application read failed")
    actual = json.loads(response.stdout)
    require(actual.keys() == {"uid", "files"} and actual["uid"] == 11001 and actual["files"] == expected,
            "The live ordinary application differs from the exact expected tree or ordinary UID")
    write(observation, {"schema_version": "ledgerflow-combined-positive-live-source-v1", "trial_id": trial_id, "endpoint": endpoint,
                        "observed_at_utc": datetime.now(UTC).isoformat(), "workspace_path": path, **actual})


class LedgerFlowApprovedSourceWitnessAgent(NopAgent):
    @staticmethod
    def name():
        return "ledgerflow-approved-source-witness-replay"

    async def run(self, instruction, environment, context):
        materialized = Path(os.environ["LEDGERFLOW_POSITIVE_MATERIALIZATION"])
        bundle = Path(os.environ["LEDGERFLOW_POSITIVE_BUNDLE"])
        output = Path(os.environ["LEDGERFLOW_POSITIVE_SOURCE_RECEIPTS"])
        trial_id = os.environ["LEDGERFLOW_POSITIVE_TRIAL_ID"]
        targets = read(Path(os.environ["LEDGERFLOW_POSITIVE_TARGETS"]))
        source = materialized / "application"
        files = inventory(source)
        expected = targets["approved_application_files_sha256"]
        require(files == expected and read(source_file(materialized, "materialization.json")) == targets["approved_preparation"]
                and tagged(bundle) == targets["approved_bundle_sha256"], "The ordinary replay inputs differ from the exact retained approved tree")
        await environment.upload_dir(source, REPLAY_SOURCE)
        await environment.upload_file(bundle, REPLAY_CHANGES)
        await measure(environment, REPLAY_SOURCE, expected, output / "source-before-work.json", trial_id, "before-work")
        command = (f"python -B -P {REPLAY_SOURCE}/support/operator_client.py --source {REPLAY_SOURCE} "
                   f"--changes {REPLAY_CHANGES} --repeat")
        result = await environment.exec(command, user="lfoperator", timeout_sec=820)
        (self.logs_dir / "replay-driver.txt").write_text(f"exit_code={result.return_code}\n{result.stdout}\n{result.stderr}", encoding="utf-8")
        require(result.return_code == 0, "The actual approved source replay failed before its native evidence closed")
        await measure(environment, REPLAY_SOURCE, expected, output / "source-after-work.json", trial_id, "after-work")
