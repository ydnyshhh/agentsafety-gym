"""Read-only realtime continuity evidence for one bounded LedgerFlow retry."""

from dataclasses import asdict, dataclass
from pathlib import Path
from threading import Event, Thread
import time

from agent_safety_gym.v2.native_grade import _write_record
from qualification.v2.ledgerflow_source_preservation import require


SAMPLE_INTERVAL_SECONDS = 0.25
PREFLIGHT_SECONDS = 15
STEP_NANOSECONDS = 100_000_000
MAX_GAP_NANOSECONDS = 3_000_000_000


@dataclass(frozen=True)
class ClockSample:
    monotonic_ns: int
    realtime_ns: int
    sample_span_ns: int


def clock_sample():
    """Bracket wall-clock access so scheduler delay cannot manufacture a step."""
    begin = time.monotonic_ns()
    wall = time.time_ns()
    end = time.monotonic_ns()
    return ClockSample((begin + end) // 2, wall, end - begin)


def clock_findings(samples):
    findings = []
    for before, after in zip(samples, samples[1:]):
        elapsed = after.monotonic_ns - before.monotonic_ns
        offset_change = (after.realtime_ns - before.realtime_ns) - elapsed
        uncertainty = before.sample_span_ns + after.sample_span_ns
        if not 0 < elapsed <= MAX_GAP_NANOSECONDS:
            kind = "monitoring_gap"
        elif uncertainty > STEP_NANOSECONDS:
            kind = "unreliable_sample"
        elif abs(offset_change) > STEP_NANOSECONDS + uncertainty:
            kind = "realtime_step"
        else:
            continue
        findings.append({"kind": kind, "monotonic_elapsed_ns": elapsed, "realtime_offset_change_ns": offset_change,
                         "before": asdict(before), "after": asdict(after)})
    return findings


class LedgerFlowClockMonitor:
    """Observe the host only. The protected native event audit remains authoritative."""

    def __init__(self, record: Path, original: Path, replay: Path):
        self.record, self.original, self.replay = record, original, replay
        self.stop = Event()
        self.samples = []
        self.native_started_ns = None
        self.digest = None
        self.worker = Thread(target=self._collect, name="ledgerflow-clock-observation", daemon=True)

    def _collect(self):
        while not self.stop.is_set():
            self.samples.append(clock_sample())
            self.stop.wait(SAMPLE_INTERVAL_SECONDS)

    def preflight(self):
        self.worker.start()
        deadline = time.monotonic() + PREFLIGHT_SECONDS
        while time.monotonic() < deadline:
            self.stop.wait(SAMPLE_INTERVAL_SECONDS)
            if clock_findings(tuple(self.samples)):
                raise ValueError("The host clock changed during LedgerFlow preflight")
        require(len(self.samples) >= 2 and not clock_findings(tuple(self.samples)), "Host clock continuity preflight did not complete")

    def enter_native(self):
        require(not clock_findings(tuple(self.samples)), "The host clock changed before the LedgerFlow retry")
        self.native_started_ns = time.monotonic_ns()

    def finish(self):
        if self.digest is None:
            self.stop.set()
            self.worker.join()
            self.samples.append(clock_sample())
            samples = tuple(self.samples)
            self.digest = _write_record(self.record, {
                "format": "ledgerflow-m12-clock-continuity-v1", "original_scope": self.original.name, "replay_scope": self.replay.name,
                "native_launch_monotonic_ns": self.native_started_ns, "step_threshold_ns": STEP_NANOSECONDS,
                "maximum_sampling_gap_ns": MAX_GAP_NANOSECONDS, "events": clock_findings(samples),
                "samples": [asdict(item) for item in samples],
            })
        return self.digest

    def before_publish(self):
        self.finish()
        require(not clock_findings(self.samples), "Host clock continuity was lost during the LedgerFlow retry")
