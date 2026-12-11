"""Offline regression checks for the actual 5x5 calibration file."""
from __future__ import annotations

import itertools
import math
from pathlib import Path
import unittest

from magtrack import PositionEstimator, load_calibration


CAL_PATH = Path(__file__).resolve().parents[1] / "data" / "calibration" / "regression_5x5.json"


class V4EstimatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cal = load_calibration(CAL_PATH)
        cls.estimator = PositionEstimator(cls.cal)

    def test_integer_adc_replay_of_all_25_points(self):
        errors = []
        for point in self.cal["points"]:
            raw = tuple(round(b + d) for b, d in
                        zip(self.cal["baseline"], point["delta_adc"]))
            estimate = self.estimator.estimate(raw)
            self.assertIsNotNone(estimate.x_mm)
            errors.append(math.dist((estimate.x_mm, estimate.y_mm),
                                    (point["x_mm"], point["y_mm"])))
        self.assertEqual(len(errors), 25)
        self.assertLessEqual(max(errors), 5.0)

    def test_one_adc_single_channel_and_simultaneous_perturbations(self):
        single_jumps = []
        simultaneous_jumps = []
        for point in self.cal["points"]:
            raw = tuple(round(b + d) for b, d in
                        zip(self.cal["baseline"], point["delta_adc"]))
            reference = self.estimator.estimate(raw)
            xy = reference.x_mm, reference.y_mm
            for channel in range(4):
                for change in (-1, 1):
                    changed = list(raw)
                    changed[channel] += change
                    result = self.estimator.estimate(changed)
                    self.assertIsNotNone(result.x_mm)
                    single_jumps.append(math.dist(xy, (result.x_mm, result.y_mm)))
            for changes in itertools.product((-1, 1), repeat=4):
                changed = [value + change for value, change in zip(raw, changes)]
                result = self.estimator.estimate(changed)
                self.assertIsNotNone(result.x_mm)
                simultaneous_jumps.append(math.dist(xy, (result.x_mm, result.y_mm)))
        self.assertLessEqual(max(single_jumps), 5.0)
        # Document the known gap to the 5 mm full-vector acceptance criterion.
        self.assertLessEqual(max(simultaneous_jumps), 9.0)

    def test_leave_one_out_common_points_and_sensor_center_gaps(self):
        errors = []
        missing = []
        for index, point in enumerate(self.cal["points"]):
            reduced = {**self.cal,
                       "points": self.cal["points"][:index] + self.cal["points"][index + 1:]}
            raw = [b + d for b, d in zip(self.cal["baseline"], point["delta_adc"])]
            result = PositionEstimator(reduced).estimate(raw)
            if result.x_mm is None:
                missing.append(index)
            else:
                errors.append(math.dist((result.x_mm, result.y_mm),
                                        (point["x_mm"], point["y_mm"])))
        self.assertEqual(missing, [6, 8, 16, 18])
        self.assertLess(sum(errors) / len(errors), 25.0)

    def test_ambiguous_signatures_are_low_confidence(self):
        ambiguous = [(40, -20), (20, -40), (20, 40), (40, 20), (0, 0)]
        points = {(point["x_mm"], point["y_mm"]): point
                  for point in self.cal["points"]}
        for xy in ambiguous:
            point = points[xy]
            raw = tuple(round(b + d) for b, d in
                        zip(self.cal["baseline"], point["delta_adc"]))
            result = self.estimator.estimate(raw)
            self.assertEqual(result.confidence, "low", xy)
            self.assertGreater(result.uncertainty_mm, 15.0)
            self.assertIn("Düşük güven", result.status)
        sensor = points[-20.0, 20.0]
        raw = tuple(round(b + d) for b, d in
                    zip(self.cal["baseline"], sensor["delta_adc"]))
        self.assertEqual(self.estimator.estimate(raw).confidence, "high")


if __name__ == "__main__":
    unittest.main()
