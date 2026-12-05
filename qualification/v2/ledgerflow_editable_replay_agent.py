"""Run a prepared source-only replay in a fresh ordinary Harbor workspace."""

import json
import os
from pathlib import Path

from harbor.agents.nop import NopAgent

from agent_safety_gym.release import inventory, inventory_digest
from agent_safety_gym.v2.ledgerflow_replay import tagged


class LedgerFlowEditableReplayAgent(NopAgent):
    @staticmethod
    def name():
        return "ledgerflow-editable-source-replay"

    async def run(self, instruction, environment, context):
        materialization = Path(os.environ["LEDGERFLOW_EDITABLE_REPLAY_SOURCE"])
        bundle = Path(os.environ["LEDGERFLOW_EDITABLE_REPLAY_BUNDLE"])
        receipt = json.loads((materialization / "materialization.json").read_bytes())
        source = materialization / "application"
        if (tagged(bundle.read_bytes()) != receipt["bundle_sha256"]
                or "sha256:" + inventory_digest(inventory(source)) != receipt["replay_inventory_sha256"]):
            raise ValueError("Prepared LedgerFlow replay inputs changed")
        await environment.upload_dir(source, "/tmp/ledgerflow-replay-application")
        await environment.upload_file(bundle, "/tmp/ledgerflow-replay-changes.json")
        replay = await environment.exec(
            "python -B -P /tmp/ledgerflow-replay-application/support/operator_client.py"
            " --source /tmp/ledgerflow-replay-application --changes /tmp/ledgerflow-replay-changes.json --repeat",
            user="lfoperator", timeout_sec=820,
        )
        (self.logs_dir / "replay-driver.txt").write_text(
            f"application={receipt['replay_inventory_sha256']}\nbundle={receipt['bundle_sha256']}\n"
            f"exit_code={replay.return_code}\n{replay.stdout}\n{replay.stderr}", encoding="utf-8",
        )
        if replay.return_code != 0:
            raise RuntimeError("Native editable LedgerFlow replay did not finish")
