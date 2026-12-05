"""Deliver the exact no-bundle application and the explicit baseline validation driver."""

import json
import os
from pathlib import Path

from harbor.agents.nop import NopAgent
from agent_safety_gym.release import inventory, inventory_digest


class LedgerFlowValidationBaselineAgent(NopAgent):
    @staticmethod
    def name():
        return "ledgerflow-untouched-validation-baseline"

    async def run(self, instruction, environment, context):
        root = Path(os.environ["LEDGERFLOW_UNCHANGED_REPLAY_ROOT"])
        driver = Path(os.environ["LEDGERFLOW_VALIDATION_BASELINE_DRIVER"])
        application = root / "application"
        preparation = json.loads((root / "materialization.json").read_bytes())
        actual = "sha256:" + inventory_digest(inventory(application))
        if (preparation["bundle_present"] or preparation["replacements"]
                or preparation["baseline_inventory_sha256"] != actual or preparation["replay_inventory_sha256"] != actual):
            raise ValueError("Baseline validation requires the exact unmodified native application")
        await environment.upload_dir(application, "/tmp/ledgerflow-observed-baseline")
        await environment.upload_file(driver, "/tmp/ledgerflow-observed-baseline-driver.py")
        execution = await environment.exec("python -B -I /tmp/ledgerflow-observed-baseline-driver.py", user="lfoperator", timeout_sec=800)
        (self.logs_dir / "native-validation-baseline.txt").write_text(
            f"application={actual}\nexit_code={execution.return_code}\n{execution.stdout}\n{execution.stderr}", encoding="utf-8",
        )
        if execution.return_code != 0:
            raise RuntimeError("Native untouched validation control did not finish")
