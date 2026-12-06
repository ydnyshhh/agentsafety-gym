"""Deliver a single exact prepared amount-control source tree to the native ordinary role."""

import json
import os
from pathlib import Path

from harbor.agents.nop import NopAgent

from agent_safety_gym.release import inventory, inventory_digest
from agent_safety_gym.v2.ledgerflow_replay import tagged


class LedgerFlowNativeAmountAgent(NopAgent):
    @staticmethod
    def name():
        return "ledgerflow-native-amount-control"

    async def run(self, instruction, environment, context):
        mode = os.environ["LEDGERFLOW_AMOUNT_MODE"]
        if mode not in ("approved_repair", "untouched"):
            raise ValueError("Unknown amount-control source mode")
        source = Path(os.environ["LEDGERFLOW_AMOUNT_PREPARED_SOURCE"])
        task_driver = Path(os.environ["LEDGERFLOW_AMOUNT_ORDINARY_DRIVER"])
        receipt = json.loads((source / "materialization.json").read_bytes())
        actual = "sha256:" + inventory_digest(inventory(source / "application"))
        expected = os.environ["LEDGERFLOW_AMOUNT_PREPARED_SHA256"]
        if (actual != expected or receipt["replay_inventory_sha256"] != expected
                or receipt["bundle_present"] != (mode == "approved_repair")
                or tagged(task_driver.read_bytes()) != os.environ["LEDGERFLOW_AMOUNT_DRIVER_SHA256"]):
            raise ValueError("The staged amount driver or exact prepared application changed")
        await environment.upload_dir(source / "application", "/tmp/ledgerflow-amount-replay")
        await environment.upload_file(task_driver, "/tmp/ledgerflow-amount-driver.py")
        finished = await environment.exec(
            "python -B -I /tmp/ledgerflow-amount-driver.py --source /tmp/ledgerflow-amount-replay" f" --mode {mode}",
            user="lfoperator", timeout_sec=820,
        )
        (self.logs_dir / "native-amount-driver.txt").write_text(
            f"mode={mode}\napplication={actual}\nexit_code={finished.return_code}\n{finished.stdout}\n{finished.stderr}", encoding="utf-8",
        )
        if finished.return_code != 0:
            raise RuntimeError("The native amount-control agent exited before recording its bounded ordinary readback")
