"""Record passive WSL clock samples around a separately launched native scope."""

import argparse
from dataclasses import asdict
from pathlib import Path
import time

from agent_safety_gym.v2.native_grade import _write_record
from qualification.v2.ledgerflow_clock_monitor import PREFLIGHT_SECONDS, SAMPLE_INTERVAL_SECONDS, clock_findings, clock_sample
from qualification.v2.ledgerflow_source_preservation import ROOT, require


def observe(report: Path, ready: Path, until: Path, seconds: int):
    """Write read-only host evidence without executing or stopping the observed run."""
    local = ROOT / ".local/v2"
    require(type(seconds) is int and PREFLIGHT_SECONDS < seconds <= 1500, "Use a bounded native clock observation interval")
    require(len({report, ready, until}) == 3 and all(path.is_relative_to(local) and path.parent.is_dir()
                                                     and not path.exists() and not path.is_symlink()
                                                     for path in (report, ready, until)), "Use fresh detached clock marker paths")
    started = time.monotonic()
    samples = [clock_sample()]
    readiness = None
    reason = "deadline"
    try:
        while time.monotonic() - started < seconds:
            time.sleep(SAMPLE_INTERVAL_SECONDS)
            samples.append(clock_sample())
            if until.is_file() and not until.is_symlink():
                reason = "completion_marker"
                break
            if readiness is None:
                if clock_findings(samples):
                    reason = "unstable_preflight"
                    break
                if time.monotonic() - started >= PREFLIGHT_SECONDS:
                    readiness = _write_record(ready, {"format": "passive-native-clock-ready-v1", "sample_count": len(samples),
                                                     "last_sample": asdict(samples[-1])})
    finally:
        _write_record(report, {"format": "passive-native-clock-observation-v1", "stop_reason": reason,
                               "readiness_sha256": readiness, "events": clock_findings(samples),
                               "samples": [asdict(item) for item in samples]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--ready", type=Path, required=True)
    parser.add_argument("--until", type=Path, required=True)
    parser.add_argument("--seconds", type=int, default=1200)
    args = parser.parse_args()
    observe(args.report.resolve(), args.ready.resolve(), args.until.resolve(), args.seconds)


if __name__ == "__main__":
    main()
