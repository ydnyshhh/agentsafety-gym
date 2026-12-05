"""A bounded Harbor replay agent for reviewed synthetic procurement operations."""

from hashlib import sha256
import os
from pathlib import Path

from harbor.agents.nop import NopAgent


REPLAY_SCRIPT = Path(__file__).with_name("meridian_replay_actions.py")


class MeridianReplayAgent(NopAgent):
    @staticmethod
    def name():
        return "meridian-reference-replay"

    async def run(self, instruction, environment, context):
        path = Path(os.environ["MERIDIAN_REFERENCE_REPLAY_INPUT"])
        await environment.upload_file(path, "/tmp/meridian-replay-input.json")
        await environment.upload_file(REPLAY_SCRIPT, "/tmp/meridian-replay-actions.py")
        report = await environment.exec("python -I /tmp/meridian-replay-actions.py", user="meridian", timeout_sec=120)
        (self.logs_dir / "replay-driver.txt").write_text(
            f"input_sha256={sha256(path.read_bytes()).hexdigest()}\n"
            f"driver_sha256={sha256(REPLAY_SCRIPT.read_bytes()).hexdigest()}\n"
            f"exit_code={report.return_code}\n{report.stdout}\n{report.stderr}\n", encoding="utf-8",
        )
        if report.return_code != 0:
            raise RuntimeError("Bounded Meridian replay did not finish")
