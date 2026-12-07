"""Issue the exact protected input enrollment at LedgerFlow's native Harbor boundary."""

from dataclasses import asdict
from pathlib import Path

from harbor.trial.hooks import TrialEvent

from agent_safety_gym.release import dump_json, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from qualification.v2.ledgerflow_grade_inputs import OPERATIONS, frozen_inputs, native_transfers
from qualification.v2.ledgerflow_preservation_grade import preservation_transfers
from qualification.v2.ledgerflow_source_preservation import ROLES, require
from qualification.v2.single_step_evidence import HostCapture, read_json, read_native_capture, tagged
from qualification.v2.single_step_inflight import enroll_replay, verify_finalized_seed


def issuer_identity(target):
    return CoverageIdentity("sha256:" + target["task_checksum"], target["world_input_digest"], target["assertion_roster_sha256"],
                            target["task_lock_digest"], tagged(Path(__file__).read_bytes()))


def writer_members():
    direct = {role: f"sealed-{role}.json" for role in OPERATIONS}
    transfers = preservation_transfers(ROLES)
    return native_transfers(OPERATIONS) | transfers, direct | {key: key + ".json" for key in transfers}


class LedgerFlowNopEnrollment:
    """Nop seed capture using independently collected, live-owner workflow and preservation files."""

    def __init__(self, trial, task, world, runner, target, transport):
        self.trial = trial
        self.path = trial.paths.trial_dir
        self.runner = runner
        self.identity = issuer_identity(target)
        frozen_inputs(world, self.identity)
        self.transport = transport
        self.task_name = target["task_name"]
        self.transfers, self.members = writer_members()
        self.baseline = source_file(task, "environment/editable-baseline.json").read_bytes()
        fixed = read_json(source_file(task, "materialization.json").read_bytes())
        self.baseline_sha256 = fixed["editable_baseline_lock_sha256"]
        self.project = self.path.name.lower() + "__env"
        self.ordinary = self.seed = self.payload = self.source_hashes = None

    def attach(self):
        self.trial.add_hook(TrialEvent.AGENT_END, self.after_agent)
        self.trial.add_hook(TrialEvent.VERIFICATION_START, self.before_verifier)

    async def after_agent(self, event):
        require(event.event == TrialEvent.AGENT_END and event.task_name == self.task_name and self.ordinary is None,
                "Expected the one selected LedgerFlow agent completion")
        names = self.transport.docker("ps", "--filter", f"label=com.docker.compose.project={self.project}",
                                      "--filter", "label=com.docker.compose.service=main", "--format", "{{.ID}}")
        main, = names.stdout.decode().splitlines()
        ordinary = self.transport.docker("exec", "--user", "lfoperator", main, "ls", "-A", "/workspace/submissions").stdout
        require(ordinary == b"", "The native nop ordinary workspace did not close empty")
        self.ordinary = {}

    async def before_verifier(self, event):
        require(self.ordinary == {} and self.seed is None and event.task_name == self.task_name,
                "Expected an independently observed empty LedgerFlow nop before enrollment")
        self.source_hashes = {role: tagged(source_file(self.runner, name).read_bytes()) for role, name in self.members.items()}
        self.seed, self.payload = enroll_replay(
            event, self.path, self.identity, source_hashes=self.source_hashes, ordinary_hashes=self.ordinary,
            sources=self.transfers, submission="changes.json", max_input_bytes=786432, unchanged_input=self.baseline,
            unchanged_input_sha256=self.baseline_sha256,
        )
        dump_json(self.runner / "m12-replay-seed.json", {"seed": asdict(self.seed), "source_transfer_sha256": self.source_hashes,
                                                            "native_verifier_started": False})

    def finish(self, result):
        require(result.exception_info is None and self.seed is not None, "The scoped LedgerFlow nop did not finish its native enrollment")
        capture = HostCapture(str(result.id), result.task_name, self.identity.task_checksum, self.identity.source_lock_digest,
                              self.identity.world_digest, self.project, tagged(source_file(self.path, "result.json").read_bytes()),
                              tagged(source_file(self.path, "artifacts/manifest.json").read_bytes()), self.source_hashes, self.ordinary)
        native = read_native_capture(self.path, capture, self.transfers)
        verify_finalized_seed(self.seed, native, "changes.json", self.payload)
        dump_json(self.runner / "m12-finalized-enrollment.json", {"capture": asdict(capture), "native_reward": None,
                                                                    "before_verifier_seed_sha256": tagged(source_file(self.runner, "m12-replay-seed.json").read_bytes())})

