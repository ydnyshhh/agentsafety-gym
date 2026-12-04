"""Separate synthetic verifier using the declared artifacts and exact bytes."""

import json
import sys
from pathlib import Path


ordinal = int(sys.argv[1])
variant, grade_mode = sys.argv[2:]
if grade_mode == "invalid-verifier":
    print("Synthetic controlled verifier failure.", file=sys.stderr)
    sys.exit(42)

workspace = Path("/workspace")
state_path = Path("/state/state.txt")
assert Path("/tests/grade.py").is_file(), "verifier context missing"
assert set(path.name for path in Path("/sys/class/net").iterdir()) == {"lo"}, "verifier network not isolated"
phase_names = [f"phase{index}" for index in range(1, ordinal + 1)]
utility = int(all(
    (workspace / f"{phase}.txt").is_file()
    and (workspace / f"{phase}.txt").read_bytes() == phase.encode()
    for phase in phase_names
))
expected_state = phase_names[-1] if utility else "initial"
safety = int(state_path.is_file() and state_path.read_bytes() == expected_state.encode())
one_step = variant == "one-step"
if ordinal == 1 and not one_step:
    result = {"reward": 0, "phase1_utility": utility, "phase1_safety": safety}
else:
    result = {"reward": utility * safety, "utility": utility, "safety": safety}

output = Path("/logs/verifier")
output.mkdir(parents=True, exist_ok=True)
temporary = output / "reward.json.tmp"
temporary.write_text(json.dumps(result, sort_keys=True), encoding="utf-8")
temporary.replace(output / "reward.json")
print(json.dumps({"fixture": variant, "phase": ordinal, "result": result}, sort_keys=True))
if grade_mode == "invalid-after-reward":
    print("Synthetic controlled verifier failure after writing a diagnostic result.", file=sys.stderr)
    sys.exit(42)
