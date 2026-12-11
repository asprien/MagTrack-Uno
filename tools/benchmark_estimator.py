"""Reproducible offline comparison on the supplied 25-point calibration.

Run from the repository root: python3 tools/benchmark_estimator.py
Compares configurations of the current estimator; no historical code is needed.
No hardware or third-party packages are used. Noise tests perturb integer ADC
frames and do not constitute independent real-world accuracy measurements.
"""
from __future__ import annotations

import itertools
import json
import math
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from magtrack import PositionEstimator  # noqa: E402


def perturbations(raw, amplitude):
    for channel in range(4):
        for change in (-amplitude, amplitude):
            changed = list(raw)
            changed[channel] += change
            yield changed
    for changes in itertools.product((-amplitude, amplitude), repeat=4):
        yield [value + change for value, change in zip(raw, changes)]


def evaluate(cal, constructor, k=None):
    def new_estimator(data):
        return constructor(data) if k is None else constructor(data, k=k)

    points = cal["points"]
    estimator = new_estimator(cal)
    training_errors = []
    loo_errors = []
    missed = []
    noise_jumps = {1: [], 2: [], 5: []}
    noise_missing = {1: 0, 2: 0, 5: 0}
    low_confidence = 0
    for index, point in enumerate(points):
        actual = point["x_mm"], point["y_mm"]
        mean_raw = [b + d for b, d in zip(cal["baseline"], point["delta_adc"])]
        raw = tuple(round(value) for value in mean_raw)
        result = estimator.estimate(raw)
        assert result.x_mm is not None
        position = result.x_mm, result.y_mm
        training_errors.append(math.dist(position, actual))
        low_confidence += getattr(result, "confidence", None) == "low"

        reduced = {**cal, "points": points[:index] + points[index + 1:]}
        loo = new_estimator(reduced).estimate(mean_raw)
        if loo.x_mm is None:
            missed.append(index)
        else:
            loo_errors.append((index, math.dist((loo.x_mm, loo.y_mm), actual)))

        for amplitude in noise_jumps:
            for changed in perturbations(raw, amplitude):
                changed_result = estimator.estimate(changed)
                if changed_result.x_mm is None:
                    noise_missing[amplitude] += 1
                else:
                    noise_jumps[amplitude].append(
                        math.dist(position, (changed_result.x_mm, changed_result.y_mm))
                    )
    return training_errors, loo_errors, missed, noise_jumps, noise_missing, low_confidence


def main():
    cal = json.loads((ROOT / "data" / "calibration" / "regression_5x5.json").read_text(encoding="utf-8"))
    methods = [
        ("current 1NN", PositionEstimator, 1),
        ("current KNN3", PositionEstimator, None),
    ]
    print("Current estimator configurations; historical calibration regression fixture.")
    print("Method       known max  LOO found  LOO mean*  ±1 max  ±2 max  ±5 max  low")
    for name, constructor, k in methods:
        train, loo, missed, jumps, noise_missing, low = evaluate(cal, constructor, k)
        common = [error for index, error in loo if index not in (6, 8, 16, 18)]
        print(f"{name:<12} {max(train):9.2f}  {len(loo):2}/25       "
              f"{statistics.mean(common):9.2f}  "
              f"{max(jumps[1]):6.2f}  {max(jumps[2]):6.2f}  "
              f"{max(jumps[5]):6.2f}  {low:3}")
        assert not any(noise_missing.values()), (name, noise_missing)
    print("* Mean error on the same 21 non-sensor-center LOO points (mm).")
    print("Noise: 8 single-channel and 16 simultaneous sign combinations per point/amplitude.")
    print("These are calibration replay and synthetic tests, not off-grid accuracy.")


if __name__ == "__main__":
    main()
