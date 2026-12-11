"""Deterministic offline checks using the active calibration and recorded ADC."""
import csv
import math
from pathlib import Path
import random
import statistics
import unittest

import app
from magtrack import Estimate, Frame, PositionEstimator, load_calibration
from temporal_tracker import StartupBaseline, TemporalTracker


ROOT = Path(__file__).resolve().parents[1]
CAL = ROOT / "data" / "calibration" / "report_5x5.json"
RECORD = ROOT / "data" / "experiments" / "test04_new_static.csv"


class LiveOptimizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cal = load_calibration(CAL)
        cls.estimator = PositionEstimator(cls.cal)

    def test_new_calibration_static_one_adc_rms(self):
        worst = 0.0
        for index, point in enumerate(self.cal["points"]):
            base = [round(b + d) for b, d in
                    zip(self.cal["baseline"], point["delta_adc"])]
            rng = random.Random(3200 + index)
            tracker = TemporalTracker(self.estimator.signal_gate, continuity=True)
            positions = []
            for sample in range(250):
                raw = tuple(value + rng.choice((-1, 0, 1)) for value in base)
                output = tracker.update(Frame(sample * 20, raw),
                                        self.estimator.estimate(raw))
                if sample >= 50 and output.x_mm is not None:
                    positions.append((output.x_mm, output.y_mm))
            center = tuple(statistics.mean(p[j] for p in positions) for j in range(2))
            worst = max(worst, statistics.mean(math.dist(p, center) ** 2
                                                for p in positions) ** 0.5)
        self.assertLessEqual(worst, 2.0)

    def test_recorded_large_transitions_reduced_without_ground_truth_claim(self):
        rows = list(csv.DictReader(RECORD.open(newline="", encoding="utf-8")))
        tracker = TemporalTracker(self.estimator.signal_gate, continuity=True)
        outputs = []
        for row in rows:
            raw = tuple(int(row[f"S{j}_adc"]) for j in range(1, 5))
            outputs.append(tracker.update(Frame(int(row["timestamp_ms"]), raw),
                                          self.estimator.estimate(raw)))
        def jumps(points):
            return sum(math.dist(a, b) > 10 for a, b in zip(points, points[1:])
                       if a is not None and b is not None)
        original = [(float(row["filtered_x_mm"]), float(row["filtered_y_mm"]))
                    if row["filtered_x_mm"] else None for row in rows]
        current = [(r.x_mm, r.y_mm) if r.x_mm is not None else None for r in outputs]
        self.assertLess(jumps(current), jumps(original))
        self.assertTrue(any(r.state == "ambiguous" and r.confidence == "low"
                            for r in outputs))

    def test_small_adc_branch_switch_is_marked_ambiguous(self):
        tracker = TemporalTracker(6, continuity=True)
        for index in range(5):
            result = tracker.update(Frame(index * 20, (500, 500, 500, 500)),
                                    Estimate(0, 0, "synthetic", 20, 0, "high", 10))
        result = tracker.update(Frame(100, (501, 500, 500, 500)),
                                Estimate(30, 0, "similar signatures", 20, 0,
                                         "low", 30))
        self.assertEqual(result.state, "ambiguous")
        self.assertEqual(result.confidence, "low")
        self.assertLess(result.x_mm, 1)

    def test_fast_real_step_is_not_permanently_blocked(self):
        tracker = TemporalTracker(6, continuity=True)
        results = []
        for index in range(25):
            moving = index >= 10
            raw = (550 if moving else 500, 500, 500, 500)
            estimate = Estimate(30 if moving else 0, 0, "synthetic", 50, 0,
                                "high", 10)
            results.append(tracker.update(Frame(index * 20, raw), estimate))
        self.assertGreaterEqual(results[12].x_mm, 27)  # <=40 ms to 90% of step
        self.assertAlmostEqual(results[-1].x_mm, 30, delta=0.1)

    def test_baseline_requires_three_uninterrupted_magnet_free_seconds(self):
        baseline = StartupBaseline((488, 494, 491, 492), duration_ms=3000)
        for index in range(75):
            self.assertIsNone(baseline.update(Frame(index * 20, (488, 494, 491, 492))))
        self.assertIsNone(baseline.update(Frame(1500, (520, 494, 491, 492))))
        for index in range(76, 227):
            value = baseline.update(Frame(index * 20, (489, 494, 491, 492)))
        self.assertEqual(value, (489, 494, 491, 492))

    def test_baseline_restarts_after_serial_gap(self):
        baseline = StartupBaseline((488, 494, 491, 492), duration_ms=3000)
        for index in range(100):
            baseline.update(Frame(index * 20, (488, 494, 491, 492)))
        self.assertIsNone(baseline.update(Frame(5000, (488, 494, 491, 492))))
        self.assertIsNone(baseline.update(Frame(7000, (488, 494, 491, 492))))
        self.assertEqual(baseline.start_ms, 7000)

    def test_live_process_uses_updated_baseline_without_writing_calibration(self):
        ui = app.TrackerUI.__new__(app.TrackerUI)
        ui.calibration = self.cal
        ui.estimator = PositionEstimator(self.cal)
        ui.filter_kind = "ema"
        ui.tracker = TemporalTracker(ui.estimator.signal_gate, continuity=True)
        ui.baseline = StartupBaseline(ui.estimator.baseline, ui.estimator.signal_gate)
        ui.recorder = None
        for index in range(151):
            result = ui.process_frame(Frame(index * 20, (489, 494, 491, 492)))
        self.assertEqual(ui.estimator.baseline, [489.0, 494.0, 491.0, 492.0])
        self.assertEqual(self.cal["baseline"][0], 488.0)
        self.assertEqual(result.state, "lost")

    def test_long_signal_loss_clears_position(self):
        tracker = TemporalTracker(6, continuity=True)
        results = []
        for index in range(25):
            present = index < 10
            estimate = (Estimate(0, 0, "synthetic", 20, 0, "high", 10) if present
                        else Estimate(None, None, "missing", 0))
            results.append(tracker.update(Frame(index * 20, (500,) * 4), estimate))
        self.assertEqual(results[10].state, "held")
        self.assertEqual(results[18].state, "lost")
        self.assertIsNone(results[-1].x_mm)

    def test_short_signal_loss_reacquires_without_promotion(self):
        tracker = TemporalTracker(6, continuity=True)
        for index in range(5):
            tracker.update(Frame(index * 20, (500,) * 4),
                           Estimate(2, 1, "synthetic", 20, 0, "low", 25))
        for index in range(5, 8):
            held = tracker.update(Frame(index * 20, (500,) * 4),
                                  Estimate(None, None, "missing", 0))
            self.assertEqual((held.state, held.confidence), ("held", "low"))
        recovered = tracker.update(Frame(160, (501, 500, 500, 500)),
                                   Estimate(2, 1, "synthetic", 20, 0, "low", 25))
        self.assertEqual((recovered.state, recovered.confidence), ("tracking", "low"))

    def test_live_cli_can_show_raw_position(self):
        args = app.make_parser().parse_args(["live", "--port", "TEST", "--show-raw",
                                             "--calibration", str(CAL)])
        self.assertTrue(args.show_raw)


if __name__ == "__main__":
    unittest.main()
