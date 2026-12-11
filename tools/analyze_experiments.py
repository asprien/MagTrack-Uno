"""Summarize a recorded run without estimating unrecorded ground-truth positions.

The default recording supports the report/poster's free-motion transition
statistics. Distances are between valid positions in adjacent original frames;
missing frames are never removed before computing transitions. The recording
contains no independent true X/Y labels, so jumps are not position errors.
Static target-error figures remain sourced to docs/report.pdf and docs/poster.pdf:
those recordings lack machine-readable target labels and segment boundaries.
"""
from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RECORDING = ROOT / "data" / "experiments" / "test06_live_optimized.csv"


def positions(rows, prefix):
    return [
        (float(row[f"{prefix}_x_mm"]), float(row[f"{prefix}_y_mm"]))
        if row[f"{prefix}_x_mm"] and row[f"{prefix}_y_mm"] else None
        for row in rows
    ]


def summarize(path):
    with path.open(newline="", encoding="utf-8-sig") as source:
        rows = list(csv.DictReader(source))
    if len(rows) < 2:
        raise ValueError("At least two recorded frames are required")
    duration_ms = (int(rows[-1]["timestamp_ms"]) - int(rows[0]["timestamp_ms"])) & 0xFFFFFFFF
    print(f"Recording: {path.name}")
    print(f"Frames: {len(rows):,}; elapsed: {duration_ms / 1000:.2f} s")
    print("Positions    valid frames  adjacent pairs  max jump (mm)  >10 mm  >20 mm")
    for prefix in ("raw", "filtered"):
        points = positions(rows, prefix)
        jumps = [math.dist(a, b) for a, b in zip(points, points[1:])
                 if a is not None and b is not None]
        maximum = f"{max(jumps):.2f}" if jumps else "n/a"
        print(f"{prefix:<12} {sum(p is not None for p in points):12d}  "
              f"{len(jumps):14d}  {maximum:>13}  "
              f"{sum(d > 10 for d in jumps):6d}  {sum(d > 20 for d in jumps):6d}")
    valid_raw = [row for row in rows if row["raw_x_mm"] and row["raw_y_mm"]]
    low = sum(row["raw_confidence"] == "low" for row in valid_raw)
    if valid_raw:
        print(f"Low-confidence raw estimates: {low}/{len(valid_raw)} "
              f"({100 * low / len(valid_raw):.1f}%)")
    print("Measured recording, not a new hardware test. No ground-truth X/Y labels.")
    print("Transition reduction measures smoothness, not absolute position accuracy.")
    print("Static target errors require the documented manual segmentation in the PDFs.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path, nargs="?", default=DEFAULT_RECORDING)
    args = parser.parse_args()
    summarize(args.recording)


if __name__ == "__main__":
    main()
