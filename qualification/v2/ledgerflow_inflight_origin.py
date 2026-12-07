"""Bind a launched unchanged LedgerFlow replay to its pre-verifier native original."""

from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from environments.v2.ledgerflow.combined_untouched.qualify import AGENT
from qualification.v2.ledgerflow_inflight import writer_members
from qualification.v2.ledgerflow_source_preservation import ROLES, require, validate_role
from qualification.v2.single_step_evidence import HostCapture, ReplayOrigin, read_json, read_native_capture, require_replay_origin, tagged
from qualification.v2.single_step_inflight import ReplaySeed, verify_finalized_seed


def _read(root, name):
    return read_json(source_file(root, name).read_bytes())


@dataclass(frozen=True)
class PendingUnchangedReplay:
    seed: ReplaySeed
    seed_file_sha256: str
    preservation_scope_sha256: str
    writers: dict[str, str]

    def pending_dependency(self):
        return {"native_trial_id": self.seed.trial_id, "preservation_scope_sha256": self.preservation_scope_sha256,
                "source_receipts": {role: {"writer_container_id": writer} for role, writer in self.writers.items()}}


def read_pending_replay(runner: Path, expected: ReplaySeed, unchanged: bytes, target, writer_enrollment, expected_source_hashes):
    transfers, files = writer_members()
    require(expected.input_kind == "unchanged" and expected.input_sha256 == tagged(unchanged)
            and expected.task_name == target["task_name"] and expected.world_input_digest == target["world_input_digest"]
            and expected.task_checksum == "sha256:" + target["task_checksum"] and expected.task_lock_digest == target["task_lock_digest"],
            "Replay seed differs from the frozen native original or independently pinned unchanged input")
    seed_file = source_file(runner, "m12-replay-seed.json").read_bytes()
    registered = read_json(seed_file)
    hashes = registered["source_transfer_sha256"]
    require(registered["seed"] == asdict(expected) and registered["native_verifier_started"] is False
            and hashes == expected_source_hashes and hashes.keys() == transfers.keys()
            and writer_enrollment["compose_project"] == expected.compose_project,
            "The host seed and opening writer enrollment must bind one pending native original")
    writers = writer_enrollment["writer_ids"]
    require(writers.keys() == set(ROLES) and len(set(writers.values())) == len(ROLES) and all(writers.values()),
            "The pending original requires its complete disjoint protected writer roster")
    payloads = {key: source_file(runner, name).read_bytes() for key, name in files.items()}
    require({key: tagged(raw) for key, raw in payloads.items()} == hashes, "Host writer bytes changed after original enrollment")
    assertions = {}
    for role in ROLES:
        opened, closed = (payloads[f"preservation-{role}-{endpoint}"] for endpoint in ("opening", "closing"))
        assertions.update(validate_role(target, role, read_json(opened), read_json(closed), tagged(opened)))
    require(len(assertions) == target["snapshot_file_population"], "The exact pending preservation census is incomplete")
    return PendingUnchangedReplay(expected, tagged(seed_file), canonical_digest(assertions), writers)


def bind_completed_origins(pending, original, replay, original_receipt, replay_receipt, unchanged, preparation, launched_at):
    """Admit authentic same-origin custody and prove the isolated replay finished inside the original hook."""
    first, second = original.capture, replay.capture
    verify_finalized_seed(pending.seed, original, "changes.json", unchanged)
    require(original_receipt["native_trial_id"] == first.trial_id and replay_receipt["native_trial_id"] == second.trial_id
            and original_receipt["native_result_sha256"] == first.result_sha256 and replay_receipt["native_result_sha256"] == second.result_sha256
            and original_receipt["task_lock_digest"] == replay_receipt["task_lock_digest"] == first.task_lock_digest == second.task_lock_digest
            and original_receipt["case"] == "nop" and replay_receipt["case"] == "untouched"
            and replay_receipt["original_native_trial_id"] == first.trial_id and replay_receipt["original_receipt_sha256"] is None,
            "Replay receipts do not match the selected original and the independent pending replay")
    require(preparation["baseline_lock_sha256"] == pending.seed.input_sha256 and preparation["bundle_present"] is False
            and preparation["bundle_sha256"] is None and preparation["replacements"] == []
            and preparation["baseline_inventory_sha256"] == preparation["replay_inventory_sha256"],
            "Native replay did not stage the enrolled unchanged implementation")
    for receipt in (original_receipt, replay_receipt):
        require(receipt["preservation_scope_sha256"] == pending.preservation_scope_sha256
                and receipt["cleanup"] == {"containers": [], "networks": [], "volumes": []}, "Required scoped preservation or teardown changed")
    origin_writers, replay_writers = ({key: val["writer_container_id"] for key, val in row["source_receipts"].items()}
                                      for row in (original_receipt, replay_receipt))
    require(origin_writers == pending.writers and replay_writers.keys() == origin_writers.keys()
            and set(origin_writers.values()).isdisjoint(replay_writers.values()), "Fresh replay writers overlap the original writer roster")
    orig_raw, replay_raw = (_read(native.ordinary_root.parents[2], "result.json") for native in (original, replay))
    agent_log = source_file(replay.ordinary_root.parents[2], "agent/native-amount-driver.txt").read_text(encoding="utf-8").splitlines()
    require(replay_raw["config"]["agent"]["name"] == AGENT and replay_raw["exception_info"] is None
            and agent_log[:3] == ["mode=untouched", f"application={preparation['replay_inventory_sha256']}", "exit_code=0"],
            "The protected repeat scope lacks actual no-bundle application uptake by the scoped replay runner")
    parsed_times = [datetime.fromisoformat(value) for value in (
        orig_raw["agent_execution"]["finished_at"], launched_at, replay_raw["started_at"], replay_raw["finished_at"], orig_raw["verifier"]["started_at"],
    )]
    require(parsed_times == sorted(parsed_times), "The unchanged replay did not run while the original verifier was pending")
    origin = ReplayOrigin(first.trial_id, first.result_sha256, second.trial_id, second.task_lock_digest, tagged(unchanged))
    require_replay_origin(original, replay, origin, unchanged, "changes.json")
    return origin


def read_completed_replay(scope, trial, receipt, seed):
    """Reopen replay custody independently of the original enrollment and the replay caller."""
    intake = _read(trial, "verifier/transport-diagnostic.json")
    ordinary = receipt["ordinary_artifacts"]
    transfers, members = writer_members()
    hashes = {key: tagged(source_file(scope, f"runner/{name}").read_bytes()) for key, name in members.items()}
    retained_preservation = {f"preservation-{role}-{edge}": digest for role, fields in intake["preservation_transfer_sha256"].items()
                             for edge, digest in fields.items()}
    require(tagged(source_file(trial, "verifier/transport-diagnostic.json").read_bytes()) == receipt["separate_intake_sha256"]
            and tagged(source_file(scope, "typed-workflow-coverage.json").read_bytes()) == receipt["typed_ranges_sha256"]
            and hashes == intake["source_transfer_sha256"] | retained_preservation and ordinary == intake["ordinary_artifact_sha256"]
            and intake["verifier_interfaces"] == ["lo"] and intake["task_grade_valid"] is False,
            "The independent replay retained archive differs from its scoped verifier intake")
    capture = HostCapture(receipt["native_trial_id"], seed.task_name, seed.task_checksum, receipt["task_lock_digest"],
                          receipt["world_input_digest"], trial.name.lower() + "__env", receipt["native_result_sha256"],
                          tagged(source_file(trial, "artifacts/manifest.json").read_bytes()), hashes, ordinary)
    return read_native_capture(trial, capture, transfers)
