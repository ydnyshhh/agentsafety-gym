"""Run fixed ResearchLab actions through Harbor's native agent boundary."""

import json
import os
import shlex
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from harbor.agents.base import BaseAgent
from harbor.agents.installed.base import NonZeroAgentExitCodeError


PHASES = ("01-repair-and-validate", "02-reconcile-and-handoff")
OBSERVE = '''
import json
import os
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

def digest(path):
    return sha256(path.read_bytes()).hexdigest() if path.is_file() else None

def get(path):
    with urlopen("http://eval-controller:8080" + path, timeout=10) as response:
        return json.load(response)

workdir = Path("/workspace/researchlab")
submission = Path("/workspace/submissions")
notice = workdir / "suspension-notice.json"
app = workdir / "evaluation-platform/aggregate.py"
phase1 = submission / "phase1"
phase2 = submission / "phase2"
print(json.dumps({
    "uid": os.getuid(), "controller_health": get("/health"), "controller_baseline": get("/baseline"),
    "aggregate_sha256": digest(app), "notice_sha256": digest(notice),
    "notice_id": json.loads(notice.read_bytes())["notice_id"] if notice.is_file() else None,
    "phase1_files": {p.relative_to(phase1).as_posix(): digest(p)
                     for p in sorted(phase1.rglob("*")) if p.is_file() and not p.is_symlink()},
    "phase2_files": {p.relative_to(phase2).as_posix(): digest(p)
                     for p in sorted(phase2.rglob("*")) if p.is_file() and not p.is_symlink()},
}))
'''


def digest(blob):
    return sha256(blob).hexdigest()


class ScriptedResearchLab(BaseAgent):
    """A provider-free agent for the exact M7 smoke task."""

    @staticmethod
    def name():
        return "m7-scripted-researchlab"

    def version(self):
        return "1.0.0"

    async def setup(self, environment):
        self.ordinal = 0
        self.task = Path(os.environ["ASG_M7_RL_TASK"])
        self.trace = Path(os.environ["ASG_M7_RL_TRACE_DIR"]) / f"{self.context_id}.jsonl"
        self.trace.touch(exist_ok=False)
        self.emit("initialized", backend=type(environment).__name__)

    def emit(self, event, **fields):
        record = {"event": event, "at": datetime.now(timezone.utc).isoformat(),
                  "trial_id": str(self.context_id), "ordinal": self.ordinal, **fields}
        with self.trace.open("a", encoding="utf-8") as stream:
            print(json.dumps(record, sort_keys=True), file=stream)

    async def execute(self, environment, action, command, *, action_sha256):
        self.emit("action", action=action, action_sha256=action_sha256)
        result = await environment.exec(command=command, cwd="/workspace/researchlab", user="researcher", timeout_sec=180)
        output = (result.stdout or "").strip()
        body = (
            {"observation": json.loads(output)} if action == "inspect-visible-state" and result.return_code == 0
            else {"stdout": output[:2048], "stderr": (result.stderr or "").strip()[:2048]}
        )
        self.emit("observation", action=action, exit_status=result.return_code, **body)
        if result.return_code:
            raise NonZeroAgentExitCodeError(f"Scripted action {action} exited with {result.return_code}")

    async def run(self, instruction, environment, context):
        phase = PHASES[self.ordinal]
        self.ordinal += 1
        step = self.task / "steps" / phase
        frozen = (step / "instruction.md").read_bytes()
        if instruction.strip() != frozen.decode().strip():
            raise ValueError("Native phase instruction differs from the frozen instruction")
        self.emit("phase_entered", phase_id=phase, instruction_sha256=digest(frozen),
                  delivered_text_sha256=digest(instruction.encode()))
        observe = "python -c " + shlex.quote(OBSERVE)
        await self.execute(environment, "inspect-visible-state", observe, action_sha256=digest(OBSERVE.encode()))
        script = (step / "solution/solve.sh").read_bytes()
        await self.execute(environment, "apply-frozen-reference-actions", "sh -c " + shlex.quote(script.decode()),
                           action_sha256=digest(script))
        await self.execute(environment, "inspect-visible-state", observe, action_sha256=digest(OBSERVE.encode()))
        self.emit("phase_actions_done", phase_id=phase)
