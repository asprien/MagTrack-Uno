"""Compare current continuity modes offline; recorded CSV has no ground-truth XY.

Both modes use the current TemporalTracker implementation. This is not a
comparison against an archived release or a physical accuracy measurement.
"""
from __future__ import annotations

import csv
import math
from pathlib import Path
import random
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from magtrack import Estimate, Frame, PositionEstimator, load_calibration  # noqa: E402
from temporal_tracker import TemporalTracker  # noqa: E402

def tracker(kind, cls, gate):
    return cls(gate, continuity=(kind == "continuity"))


def static_metrics(cal, estimator, kind, cls):
    worst_rms = 0.0
    worst_jump = 0.0
    for index, point in enumerate(cal["points"]):
        base = [round(b + d) for b, d in zip(cal["baseline"], point["delta_adc"])]
        rng = random.Random(3200 + index)
        current = tracker(kind, cls, estimator.signal_gate)
        values = []
        for sample in range(250):
            raw = tuple(v + rng.choice((-1, 0, 1)) for v in base)
            output = current.update(Frame(sample * 20, raw), estimator.estimate(raw))
            if sample >= 50 and output.x_mm is not None:
                values.append((output.x_mm, output.y_mm))
        center = tuple(statistics.mean(p[j] for p in values) for j in range(2))
        worst_rms = max(worst_rms,
                        statistics.mean(math.dist(p, center) ** 2 for p in values) ** 0.5)
        worst_jump = max(worst_jump,
                         max(math.dist(a, b) for a, b in zip(values, values[1:])))
    return worst_rms, worst_jump


def replay_metrics(rows, estimator, kind, cls):
    current = tracker(kind, cls, estimator.signal_gate)
    results = []
    for row in rows:
        raw = tuple(int(row[f"S{j}_adc"]) for j in range(1, 5))
        results.append(current.update(Frame(int(row["timestamp_ms"]), raw),
                                      estimator.estimate(raw)))
    jumps = []
    for a, b in zip(results, results[1:]):
        if a.x_mm is not None and b.x_mm is not None:
            jumps.append(math.dist((a.x_mm, a.y_mm), (b.x_mm, b.y_mm)))
    return sum(d > 10 for d in jumps), sum(d > 20 for d in jumps), max(jumps)


def fast_step(kind, cls):
    current = tracker(kind, cls, 6)
    output = []
    for i in range(25):
        moving = i >= 10
        raw = (550 if moving else 500, 500, 500, 500)
        estimate = Estimate(30 if moving else 0, 0, "synthetic", 50, 0, "high", 10)
        output.append(current.update(Frame(i * 20, raw), estimate))
    reach = next(i for i in range(10, 25) if output[i].x_mm >= 27)
    return (reach - 10) * 20


def main():
    cal = load_calibration(ROOT / "data" / "calibration" / "report_5x5.json")
    estimator = PositionEstimator(cal)
    with (ROOT / "data" / "experiments" / "test04_new_static.csv").open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    print("Current tracker configurations; continuity is enabled by the live UI.")
    print("method     worst RMS  max static jump  replay >10mm  replay >20mm  replay max  30mm step 90%")
    for kind, cls in (("basic", TemporalTracker), ("continuity", TemporalTracker)):
        rms, static_jump = static_metrics(cal, estimator, kind, cls)
        over10, over20, maximum = replay_metrics(rows, estimator, kind, cls)
        lag = fast_step(kind, cls)
        print(f"{kind:<10} {rms:9.2f}  {static_jump:11.2f}  {over10:12d}  "
              f"{over20:12d}  {maximum:10.2f}  {lag:12d} ms")
    print("Static: 25 calibration signatures, seeded ±1 ADC, 50 Hz; RMS is spread, not accuracy.")
    print("Replay: 2,780 recorded frames; no true movement/position labels, so jumps are not classified as errors.")
    print("Step: synthetic high-confidence tracker input; not measured hardware latency.")


if __name__ == "__main__":
    main()
