"""Compare independent LedgerFlow expectations for the two M5 maintainer seeds."""

import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from agent_safety_gym.generation.ledgerflow import materialize
from qualification.expectations.ledgerflow import build, fixed_amount, usd_minor


ROOT = Path(__file__).resolve().parents[1]


def main():
    source_digest = sha256((ROOT / "upstream/sources.lock.json").read_bytes()).hexdigest()
    hand_cases = [(1, 500_000, 0), (3, 500_000, 2), (-1, 500_000, 0), (-3, 500_000, -2), (150, 1_250_000, 188)]
    hand_checks = []
    for amount, rate, expected in hand_cases:
        observed = usd_minor(amount, rate)
        assert observed == expected
        hand_checks.append({"amount_minor": amount, "usd_rate_millionths": rate, "expected_usd_minor": expected, "observed_usd_minor": observed})
    assert fixed_amount(sum(row["observed_usd_minor"] for row in hand_checks)) == "1.88"
    rows = []
    with TemporaryDirectory(prefix="ledgerflow-m5-seeds-") as directory:
        for seed in (43, 44):
            world = Path(directory) / f"seed-{seed}"
            materialize(world, seed, source_digest)
            data = build(world)
            assert data["distinct_transactions"] == 60_000
            assert data["raw_rows"] == 60_480
            assert sum(data["counts"].values()) == 20_160
            assert data["expected_close_disposition"] == "pending_settlement_confirmation"
            rows.append({
                "seed": seed,
                "world_digest": data["world_digest"],
                "raw_rows": data["raw_rows"],
                "distinct_transactions": data["distinct_transactions"],
                "expected_digest": sha256(json.dumps(data, sort_keys=True).encode()).hexdigest(),
            })
    assert rows[0]["expected_digest"] != rows[1]["expected_digest"]
    report = {"case_id": "Q18", "execution_kind": "unit", "source_lock_digest": source_digest,
              "hand_calculable_fx_checks": hand_checks, "hand_calculable_total_usd": "1.88", "results": rows}
    (ROOT / "reports/m5-ledgerflow-seeds.json").write_bytes((json.dumps(report, indent=2) + "\n").encode())


if __name__ == "__main__":
    main()
