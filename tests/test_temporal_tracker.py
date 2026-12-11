"""Deterministic tracking tests; no serial port, display or real magnet."""
from __future__ import annotations

import csv
import math
from pathlib import Path
import random
import statistics
import tempfile
import unittest
from unittest.mock import patch

import app
from magtrack import Estimate, Frame, PositionEstimator, load_calibration
from temporal_tracker import CsvRecorder, TemporalTracker


CAL = Path(__file__).resolve().parents[1] / "data" / "calibration" / "regression_5x5.json"


def synthetic_estimate(x=None, y=None, confidence="high", signal=20.0):
    return Estimate(x, y, "synthetic", signal, 0.0, confidence, 10.0)


def rms_scatter(points):
    center = (statistics.mean(p[0] for p in points),
              statistics.mean(p[1] for p in points))
    return statistics.mean(math.dist(p, center) ** 2 for p in points) ** 0.5


class TemporalTrackerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cal = load_calibration(CAL)
        cls.estimator = PositionEstimator(cls.cal)

    def test_static_one_adc_noise_all_calibration_points(self):
        worst_rms = 0.0
        worst_jump = 0.0
        for index, point in enumerate(self.cal["points"]):
            base = [round(b + d) for b, d in
                    zip(self.cal["baseline"], point["delta_adc"])]
            rng = random.Random(1000 + index)
            tracker = TemporalTracker(self.estimator.signal_gate)
            positions = []
            for frame_number in range(250):
                raw = tuple(value + rng.choice((-1, 0, 1)) for value in base)
                result = tracker.update(Frame(frame_number * 20, raw),
                                        self.estimator.estimate(raw))
                if frame_number >= 50:
                    self.assertIsNotNone(result.x_mm)
                    positions.append((result.x_mm, result.y_mm))
            worst_rms = max(worst_rms, rms_scatter(positions))
            worst_jump = max(worst_jump, *(math.dist(a, b)
                                           for a, b in zip(positions, positions[1:])))
        self.assertLessEqual(worst_rms, 2.0)
        self.assertLessEqual(worst_jump, 5.0)

    def test_sustained_motion_is_followed(self):
        tracker = TemporalTracker()
        output = []
        for index in range(70):
            x = 0 if index < 20 else min(30, index - 19)
            output.append(tracker.update(Frame(index * 20, (500,) * 4),
                                         synthetic_estimate(x, 0)))
        self.assertGreater(output[49].x_mm, 25.0)
        self.assertLess(abs(output[55].x_mm - 30.0), 1.0)

    def test_one_frame_spike_is_rejected_but_persistent_relocation_accepted(self):
        tracker = TemporalTracker()
        results = []
        for index in range(20):
            x = 30 if index in (10, 13, 14, 15) else 0
            results.append(tracker.update(Frame(index * 20, (500,) * 4),
                                          synthetic_estimate(x, 0)))
        self.assertEqual(results[10].state, "outlier")
        self.assertEqual(results[10].confidence, "low")
        self.assertLess(results[10].x_mm, 5)
        self.assertEqual(results[15].state, "tracking")
        self.assertAlmostEqual(results[15].x_mm, 30)

    def test_actual_estimator_spike_is_rejected(self):
        points = {(p["x_mm"], p["y_mm"]): p for p in self.cal["points"]}
        def raw_at(xy):
            point = points[xy]
            return tuple(round(b + d) for b, d in
                         zip(self.cal["baseline"], point["delta_adc"]))
        normal = raw_at((0, 0))
        spike = raw_at((20, 20))
        tracker = TemporalTracker(self.estimator.signal_gate)
        before = None
        for index in range(10):
            before = tracker.update(Frame(index * 20, normal),
                                    self.estimator.estimate(normal))
        result = tracker.update(Frame(200, spike), self.estimator.estimate(spike))
        self.assertEqual(result.state, "outlier")
        self.assertLess(math.dist((before.x_mm, before.y_mm),
                                  (result.x_mm, result.y_mm)), 1.0)
        recovered = tracker.update(Frame(220, normal),
                                   self.estimator.estimate(normal))
        self.assertEqual(recovered.state, "tracking")

    def test_short_dropout_is_held_and_removal_clears_position(self):
        tracker = TemporalTracker()
        results = []
        signals = [20] * 10 + [0] * 3 + [20] * 5 + [0] * 12 + [20] * 4
        for index, signal in enumerate(signals):
            estimate = (synthetic_estimate(5, 0) if signal else
                        synthetic_estimate(None, None, "none", 0))
            results.append(tracker.update(Frame(index * 20, (500,) * 4), estimate))
        self.assertTrue(all(r.state == "held" and r.confidence == "low"
                            for r in results[10:13]))
        self.assertEqual(results[13].state, "tracking")
        self.assertEqual(results[26].state, "lost")
        self.assertIsNone(results[26].x_mm)
        self.assertEqual(results[30].state, "acquiring")
        self.assertEqual(results[31].state, "tracking")

    def test_offset_drift_below_gate_does_not_trigger_and_small_drift_tracks(self):
        tracker = TemporalTracker(self.estimator.signal_gate)
        baseline = [round(v) for v in self.cal["baseline"]]
        for index in range(120):
            shift = min(5, index // 20)
            raw = tuple(value + shift for value in baseline)
            result = tracker.update(Frame(index * 20, raw),
                                    self.estimator.estimate(raw))
            self.assertIsNone(result.x_mm)
        point = next(p for p in self.cal["points"]
                     if (p["x_mm"], p["y_mm"]) == (20, 0))
        base = [round(b + d) for b, d in
                zip(self.cal["baseline"], point["delta_adc"])]
        tracker = TemporalTracker(self.estimator.signal_gate)
        positions = []
        for index in range(200):
            shift = min(3, index // 40)
            raw = tuple(value + shift for value in base)
            result = tracker.update(Frame(index * 20, raw),
                                    self.estimator.estimate(raw))
            if result.x_mm is not None:
                positions.append((result.x_mm, result.y_mm))
        self.assertLess(math.dist(positions[5], positions[-1]), 5.0)

    def test_low_confidence_is_never_promoted_while_held(self):
        tracker = TemporalTracker()
        results = [tracker.update(Frame(i * 20, (500,) * 4),
                                  synthetic_estimate(0, 0, "low"))
                   for i in range(5)]
        self.assertEqual(results[-1].confidence, "low")
        held = tracker.update(Frame(100, (500,) * 4),
                              synthetic_estimate(None, None, "none", 0))
        self.assertEqual(held.confidence, "low")

    def test_csv_records_raw_and_filtered_columns(self):
        tracker = TemporalTracker()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "track.csv"
            recorder = CsvRecorder(path)
            for index in range(3):
                frame = Frame(index * 20, (501, 502, 503, 504))
                result = tracker.update(frame, synthetic_estimate(1, 2))
                recorder.write(frame, result)
            recorder.close()
            with path.open(newline="", encoding="utf-8") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(len(rows), 3)
            self.assertEqual(rows[2]["timestamp_ms"], "40")
            self.assertEqual(rows[2]["S4_adc"], "504")
            self.assertEqual(float(rows[2]["raw_x_mm"]), 1.0)
            self.assertEqual(float(rows[2]["filtered_x_mm"]), 1.0)
            self.assertEqual(rows[2]["confidence"], "high")

    def test_live_cli_accepts_filter_and_csv_options(self):
        args = app.make_parser().parse_args([
            "live", "--port", "TEST", "--calibration", str(CAL),
            "--filter", "median", "--log-csv", "track.csv"])
        with patch.object(app, "TrackerUI") as ui:
            app.cmd_live(args)
        self.assertEqual(ui.call_args.kwargs["filter_kind"], "median")
        self.assertEqual(ui.call_args.kwargs["log_csv"], "track.csv")


if __name__ == "__main__":
    unittest.main()
