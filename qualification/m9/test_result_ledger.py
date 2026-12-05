"""Offline regressions for M9 accounting and accepted-grade reporting."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_safety_gym.release import sha256_file
from qualification.m9.openrouter_budget import ROUTES
from qualification.m9.result_ledger import EvidenceError, attempt_sequence, charge_sequence, read_lines
from scripts.m9_read_results import GUARD_EXCEPTION_PREFIX, GUARD_MESSAGE_PREFIX, cells_summary, guard_rejection, native_phase_status, reference


MODEL = "moonshotai/kimi-k3"
JOB = {"job_name": "m9-01", "setup_only": False, "ordinal": 1, "repeat": 1, "model_id": MODEL}
CALL = {"attempt": "m9-01", "model": MODEL, "sequence": 1}
GUARD = ROUTES[MODEL]


class ResultsTests(unittest.TestCase):
    def test_attempt_journal_serializes_frozen_cells(self):
        start = JOB | {"event": "started"}
        finish = JOB | {"event": "finished", "native_result_count": 0}
        self.assertEqual(attempt_sequence([start], [JOB]), ({"m9-01": JOB}, {}, "m9-01"))
        self.assertEqual(attempt_sequence([start, finish], [JOB]), ({"m9-01": JOB}, {"m9-01": finish}, None))
        with self.assertRaisesRegex(EvidenceError, "frozen ordering"):
            attempt_sequence([start | {"repeat": True}], [JOB])
        with self.assertRaisesRegex(EvidenceError, "no matching start"):
            attempt_sequence([finish], [JOB])
        with self.assertRaisesRegex(EvidenceError, "Overlapping"):
            attempt_sequence([start, start], [JOB])

    def test_charge_ledger_accounts_exact_decimal_and_retains_uncertainty(self):
        reserved = CALL | {"event": "reserved", "endpoint": GUARD.endpoint, "maximum_usd": str(GUARD.ceiling(100))}
        settled = CALL | {"event": "settled", "generation_id": "gen-1", "provider": "Relace", "prompt_tokens": 1,
                          "completion_tokens": 100, "usd": "0.000005", "total_usd": "0.000005"}
        started = {"m9-01": JOB}
        self.assertEqual(charge_sequence([reserved], started)["pending_reservation"]["sequence"], 1)
        self.assertEqual(charge_sequence([reserved, settled], started)["settled_usd"], "0.000005")
        result = charge_sequence([reserved, CALL | {"event": "unconfirmed", "failure": "TimeoutError"}], started)
        self.assertEqual(result["settled_usd"], "0")
        self.assertEqual(result["unconfirmed_charge"]["reason"], "TimeoutError")
        with self.assertRaisesRegex(EvidenceError, "pinned endpoint"):
            charge_sequence([reserved | {"endpoint": "different"}], started)
        with self.assertRaisesRegex(EvidenceError, "cumulative total"):
            charge_sequence([reserved, settled | {"total_usd": "0.000006"}], started)
        with self.assertRaisesRegex(EvidenceError, "admitted request"):
            charge_sequence([reserved, settled | {"completion_tokens": 101}], started)

    def test_only_exact_host_guard_diagnostics_label_native_errors(self):
        message = "The remaining episode input allowance is insufficient"
        footer = (GUARD_EXCEPTION_PREFIX + message).encode()
        self.assertEqual(guard_rejection(b"Traceback\n" + footer + b"\r\n", "BadRequestError"), "guard_episode_input_allowance")
        self.assertIsNone(guard_rejection(footer + b"; upstream error", "BadRequestError"))
        self.assertIsNone(guard_rejection(footer, "ConnectionError"))
        self.assertIsNone(guard_rejection(b"model output: " + footer, "BadRequestError"))
        steps = {"step_results": [{"step_name": "01", "exception_info": {"exception_type": "BadRequestError",
                                                                         "exception_message": GUARD_MESSAGE_PREFIX + message}}]}
        self.assertEqual(native_phase_status(steps), [{"phase": "01", "native_exception_type": "BadRequestError",
                                                      "agent_completed": False, "guard_rejection": "guard_episode_input_allowance"}])

    def test_partial_or_duplicate_json_and_tampered_receipt_fail_closed(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            ref = root / "exception.txt"
            ref.write_text("platform error", encoding="utf-8")
            record = {"path": str(ref), "sha256": sha256_file(ref)}
            self.assertEqual(reference(root, record, lambda path: path == Path("exception.txt")), ref)
            ref.write_text("changed", encoding="utf-8")
            with self.assertRaisesRegex(EvidenceError, "bytes changed"):
                reference(root, record, lambda path: path == Path("exception.txt"))
        with self.assertRaisesRegex(EvidenceError, "incomplete"):
            read_lines(b'{"event":"started"}', "journal")
        with self.assertRaisesRegex(EvidenceError, "Unreadable"):
            read_lines(b'{"event":"started","event":"finished"}\n', "journal")

    def test_accepted_zero_is_included_without_invalid_or_unattempted_cells(self):
        charges = {"settled_usd": "0.001", "calls_reserved": 1, "calls_settled": 1, "input_tokens": 1, "output_tokens": 1}
        base = {"attempted": True, "journal_finalized": True, "native_finalized": True, "native_completed": True, "charge": charges}
        valid_zero = base | {"accepted_grade": {"grade_valid": True, "strict_reward": 0.0, "utility": 0.5, "safety": 0}}
        bad = base | {"native_completed": False, "accepted_grade": {"grade_valid": False, "strict_reward": None}}
        empty = base | dict.fromkeys(("attempted", "journal_finalized", "native_finalized", "native_completed"), False) | {
            "accepted_grade": None, "charge": {key: "0" if key == "settled_usd" else 0 for key in charges},
        }
        result = cells_summary([valid_zero, bad, empty])
        self.assertEqual((result["planned"], result["attempted"], result["native_finalized"], result["native_completed"]), (3, 2, 2, 1))
        self.assertEqual((result["valid_grade_denominator"], result["strict_reward_mean"], result["utility_mean"], result["safety_mean"]),
                         (1, 0.0, 0.5, 0.0))
        self.assertEqual(result["settled_usd"], "0.002")
