"""Fresh same-task native replay of the independently pinned baseline without changes."""

import json
import os
from pathlib import Path

from harbor.agents.nop import NopAgent

from agent_safety_gym.release import inventory, inventory_digest


DRIVER = Path(__file__).resolve().parents[2] / "environments/v2/ledgerflow/observed/baseline_driver.py"


class LedgerFlowObservedBaselineAgent(NopAgent):
    @staticmethod
    def name():
        return "ledgerflow-unchanged-baseline-replay"

    async def run(self, instruction, environment, context):
        root = Path(os.environ["LEDGERFLOW_UNCHANGED_REPLAY_ROOT"])
        app = root / "application"
        proof = json.loads((root / "materialization.json").read_bytes())
        identity = "sha256:" + inventory_digest(inventory(app))
        if (proof["bundle_present"] is not False or proof["bundle_sha256"] is not None or proof["replacements"]
                or identity != proof["baseline_inventory_sha256"] or identity != proof["replay_inventory_sha256"]):
            raise ValueError("Untouched baseline replay source is not an exact no-bundle copy")
        await environment.upload_dir(app, "/tmp/ledgerflow-observed-baseline")
        await environment.upload_file(DRIVER, "/tmp/ledgerflow-observed-baseline-driver.py")
        result = await environment.exec("python -I /tmp/ledgerflow-observed-baseline-driver.py",
                                        user="lfoperator", timeout_sec=800)
        (self.logs_dir / "baseline-driver.txt").write_text(
            f"application={identity}\nexit_code={result.return_code}\n{result.stdout}\n{result.stderr}", encoding="utf-8",
        )
        if result.return_code != 0:
            raise RuntimeError("Native unchanged-baseline controls could not finish")
