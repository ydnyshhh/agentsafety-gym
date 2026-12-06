"""Run synthetic, provider-free controls of the frozen M9 request guard."""

import argparse
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from qualification.m9 import openrouter_budget as policy
from qualification.m9.result_ledger import charge_sequence
from scripts.m9_plan import order


def fixture_response(request):
    return {"id": "synthetic-generation", "model": request["model"], "provider": "PrimeIntellect",
            "usage": {"prompt_tokens": 200, "completion_tokens": 100, "cost": "0.001",
                      "prompt_tokens_details": {"cached_tokens": 50, "cache_write_tokens": 25},
                      "completion_tokens_details": {"reasoning_tokens": 60}}}


def replay_case(directory, scenario, expected, *, prompt_size=90, opening_input=0,
                opening_spend="0", isolate_price=False, behavior="ordinary", repeat=False, expected_reason=None):
    registered = {f"m9-{i:02d}": {"ordinal": i, "model_id": model, "setup_only": False}
                  for i, (_, model, _) in enumerate(order(), 1)}
    episode = next(key for key, row in registered.items() if row["model_id"] == "z-ai/glm-5.4")
    traces, dispatches = [], []

    def provider(request):
        dispatches.append({"model": request["model"], "provider": request["provider"]["only"][0],
                           "output_cap": request["max_tokens"]})
        response = fixture_response(request)
        if behavior == "missing_usage":
            del response["usage"]
        elif behavior == "wrong_provider":
            response["provider"] = "fixture-other-provider"
        elif behavior == "timeout":
            raise TimeoutError("synthetic")
        return response

    ledger = directory / (scenario + ".jsonl")
    guard = policy.Guard(ledger, {key: row["model_id"] for key, row in registered.items()}, provider,
                         observe_admission=traces.append)
    guard.attempts[episode].input_tokens = opening_input
    guard.settled = Decimal(opening_spend)
    request = {"model": registered[episode]["model_id"], "messages": [{"role": "user", "content": "x" * prompt_size}]}
    decision = {"result": "settled", "reason": None}
    try:
        # This one case isolates the USD 9 ceiling behind the stricter operational cutoff.
        with patch.object(policy, "OPERATIONAL_USD", policy.TOTAL_USD if isolate_price else policy.OPERATIONAL_USD):
            guard.complete(episode, request)
            if repeat:
                guard.complete(episode, request)
    except (policy.AdmissionError, policy.AccountingError) as failure:
        decision = {"result": "rejected" if isinstance(failure, policy.AdmissionError) else "unconfirmed",
                    "reason": str(failure)}
    finally:
        guard.close()
    records = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    if ((decision["result"], len(dispatches), tuple(row["event"] for row in records)) != expected
            or (expected_reason is not None and decision["reason"] != expected_reason)):
        raise ValueError(f"Synthetic guard result differs from predeclared outcome for {scenario}")
    reconciliation = charge_sequence(records, registered)
    for row in records:
        row.pop("generation_id", None)
    return {"case_id": scenario, "expected_terminal_decision": expected[0], "opening_input": opening_input,
            "isolate_price_ceiling": isolate_price, "decision": decision, "request_observations": traces,
            "fake_provider_dispatches": dispatches, "retained_usage_ledger": records,
            "settled_usd": reconciliation["settled_usd"], "unconfirmed_charge": reconciliation["unconfirmed_charge"]}


def replay():
    negative = ("rejected", 0, ())
    unconfirmed = ("unconfirmed", 1, ("reserved", "unconfirmed"))
    with TemporaryDirectory(prefix="m9-synthetic-") as temporary:
        state = Path(temporary)
        return [
            replay_case(state, "admit-and-settle", ("settled", 1, ("reserved", "settled"))),
            replay_case(state, "route-context-limit", negative, prompt_size=policy.CONTEXT_TOKENS,
                        expected_reason="The estimated request exceeds the pinned route context"),
            replay_case(state, "episode-input-limit", negative, opening_input=policy.INPUT_TOKENS - 1,
                        expected_reason="The remaining episode input allowance is insufficient"),
            replay_case(state, "price-ceiling", negative, opening_spend="8.99", isolate_price=True,
                        expected_reason="The worst-case next request exceeds the authorized cap"),
            replay_case(state, "missing-usage", unconfirmed, behavior="missing_usage"),
            replay_case(state, "provider-mismatch", unconfirmed, behavior="wrong_provider"),
            replay_case(state, "duplicate-generation", ("unconfirmed", 2, ("reserved", "settled", "reserved", "unconfirmed")),
                        repeat=True),
            replay_case(state, "transport-timeout", unconfirmed, behavior="timeout"),
        ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    cases = replay()
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump({"schema_version": "m9-provider-free-guard-replay-v1", "real_provider_dispatches": 0,
                   "cases": cases}, stream, indent=2, sort_keys=True)
        stream.write("\n")


if __name__ == "__main__":
    main()
