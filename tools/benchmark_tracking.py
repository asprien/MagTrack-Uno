"""Repeatable offline temporal tracking comparison. Run from the repository root.

Uses current TemporalTracker with continuity=False, comparing median and EMA.
This diagnostic configuration differs from the live UI continuity=True default."""
from __future__ import annotations

import json
import math
from pathlib import Path
import random
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from magtrack import Estimate, Frame, PositionEstimator  # noqa: E402
from temporal_tracker import TemporalTracker  # noqa: E402


def scatter(points):
    center = (statistics.mean(p[0] for p in points),
              statistics.mean(p[1] for p in points))
    return statistics.mean(math.dist(p, center) ** 2 for p in points) ** 0.5


def static_metrics(cal, estimator, kind):
    raw_rms, raw_jumps, filtered_rms, jumps = [], [], [], []
    for index, point in enumerate(cal["points"]):
        base = [round(b + d) for b, d in
                zip(cal["baseline"], point["delta_adc"])]
        rng = random.Random(1000 + index)
        tracker = TemporalTracker(estimator.signal_gate, kind)
        raw_positions, filtered_positions = [], []
        for frame_number in range(250):
            raw = tuple(value + rng.choice((-1, 0, 1)) for value in base)
            estimate = estimator.estimate(raw)
            result = tracker.update(Frame(frame_number * 20, raw), estimate)
            if frame_number >= 50 and result.x_mm is not None:
                raw_positions.append((estimate.x_mm, estimate.y_mm))
                filtered_positions.append((result.x_mm, result.y_mm))
        raw_rms.append(scatter(raw_positions))
        raw_jumps.append(max(math.dist(a, b) for a, b in
                             zip(raw_positions, raw_positions[1:])))
        filtered_rms.append(scatter(filtered_positions))
        jumps.append(max(math.dist(a, b) for a, b in
                         zip(filtered_positions, filtered_positions[1:])))
    return max(raw_rms), max(raw_jumps), max(filtered_rms), max(jumps)


def ramp_lag(kind):
    tracker = TemporalTracker(filter_kind=kind)
    output = []
    for index in range(80):
        x = 0 if index < 20 else min(30, index - 19)
        estimate = Estimate(x, 0, "synthetic", 20, 0, "high", 10)
        output.append(tracker.update(Frame(index * 20, (500,) * 4), estimate))
    first_close = next(i for i in range(49, 80)
                       if output[i].x_mm is not None and abs(output[i].x_mm - 30) <= 1)
    return (first_close - 49) * 20


def loss_timing():
    tracker = TemporalTracker()
    output = []
    for index in range(27):
        present = index < 10 or index >= 22
        estimate = (Estimate(5, 0, "synthetic", 20, 0, "high", 10) if present else
                    Estimate(None, None, "missing", 0))
        output.append(tracker.update(Frame(index * 20, (500,) * 4), estimate))
    clear = next(i for i in range(10, 22) if output[i].state == "lost")
    reacquire = next(i for i in range(22, 27) if output[i].state == "tracking")
    return (clear - 10) * 20, (reacquire - 22) * 20


def main():
    cal = json.loads((ROOT / "data" / "calibration" / "regression_5x5.json").read_text(encoding="utf-8"))
    estimator = PositionEstimator(cal)
    print("Filter    worst RMS  max static jump  ramp settle ≤1mm")
    raw, raw_jump, _, _ = static_metrics(cal, estimator, "ema")
    print(f"{'raw':<8} {raw:9.2f}  {raw_jump:15.2f}  {0:15} ms")
    for kind in ("median", "ema"):
        _, _, filtered, jump = static_metrics(cal, estimator, kind)
        print(f"{kind:<8} {filtered:9.2f}  {jump:15.2f}  {ramp_lag(kind):15} ms")
    print("50 Hz synthetic frames; ±1 ADC per channel, 25 calibration signatures, seeded noise.")
    clear_ms, reacquire_ms = loss_timing()
    print(f"Long loss clears in {clear_ms} ms; reacquisition takes {reacquire_ms} ms "
          "from first valid frame.")
    print("Ramp lag is after a synthetic 30 mm move ends; not a hardware latency measurement.")


if __name__ == "__main__":
    main()
