"""V2 regression tests: coordinate orientation, calibrated outer region, audit."""
from __future__ import annotations

import math
from pathlib import Path
import random
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import app
from magtrack import (
    Frame, PositionEstimator, SENSOR_XY, demo_calibration, guided_grid,
    load_calibration, sensor_index_at, sensor_sample_warning, synth_raw,
)


class FakePort:
    def __enter__(self):
        return self
    def __exit__(self, *_):
        return False
    def reset_input_buffer(self):
        pass


class MappingTests(unittest.TestCase):
    def test_top_to_bottom_calibration_order(self):
        grid = guided_grid(5, 40)
        self.assertEqual(len(grid), 25)
        self.assertEqual(grid[0], (-40, 40))  # top left
        self.assertEqual(grid[4], (40, 40))
        self.assertEqual(grid[20], (-40, -40))  # bottom left
        self.assertEqual(grid[-1], (40, -40))
        self.assertEqual([grid[i-1] for i in (7, 9, 17, 19)], SENSOR_XY)
        for point in SENSOR_XY:
            self.assertIn(point, grid)

    def test_physical_channel_labels(self):
        self.assertEqual([sensor_index_at(*p) for p in SENSOR_XY], [0, 1, 2, 3])
        self.assertIsNone(sensor_index_at(0, 0))
        self.assertIsNone(sensor_sample_warning(-20, 20, [375, -8, -3, -5]))
        self.assertIn('S3', sensor_sample_warning(-20, 20, [0, 1, 375, 0]))
        self.assertIn('S1', sensor_sample_warning(-20, 20, [0, 1, 375, 0]))
        self.assertIsNone(sensor_sample_warning(-20, 20, [-365, 0, 0, 0]))  # polarity can reverse

    def test_wrong_orientation_is_blocked_before_save(self):
        points = guided_grid(3, 20)
        # First wizard point is physically S1 (top left).
        # Accidentally put magnet on S3 => must fail instead of saving wrong JSON.
        first = synth_raw(*SENSOR_XY[2], noise_adc=0)
        zero = (505, 514, 509, 516)
        captures = [
            [Frame(i, zero) for i in range(30)],
            [Frame(i, first) for i in range(30)]
        ]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'must_not_exist.json'
            args = SimpleNamespace(grid=3, half_span_mm=20.0,
                                   sample_seconds=1.6, height_mm=None,
                                   port='TEST', output=str(path))
            with patch('builtins.input', return_value=''), \
                 patch('app.connect_wait', return_value=FakePort()), \
                 patch('app.capture_frames', side_effect=captures):
                with self.assertRaisesRegex(RuntimeError, 'eşleşmeyle kaydedilmedi'):
                    app.cmd_calibrate(args)
            self.assertFalse(path.exists())

    def test_extended_area_interpolates_outside_sensor_square(self):
        cal = demo_calibration(grid=5, half_span_mm=40)
        est = PositionEstimator(cal)
        rng = random.Random(7)
        cases = [(x,y) for x in (-27,-21,21,27) for y in (-27,-21,21,27)]
        errs = []
        for x,y in cases:
            result = est.estimate(synth_raw(x,y,rng,noise_adc=0.4))
            self.assertIsNotNone(result.x_mm)
            errs.append(math.dist((x,y),(result.x_mm,result.y_mm)))
        self.assertLess(sum(errs)/len(errs), 9.0)

    def test_sensor_audit_with_correct_calibration(self):
        cal = demo_calibration(grid=5, half_span_mm=40)
        from magtrack import save_calibration
        captures = [
            [Frame(i, synth_raw(x,y,noise_adc=0)) for i in range(30)]
            for x,y in SENSOR_XY
        ]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'cal.json'
            save_calibration(path, cal)
            args = SimpleNamespace(port='TEST', calibration=str(path),
                                   sample_seconds=1.6, max_error_mm=12)
            with patch('builtins.input', return_value=''), \
                 patch('app.connect_wait', return_value=FakePort()), \
                 patch('app.capture_frames', side_effect=captures):
                app.cmd_audit(args)

    def test_sensor_audit_detects_flipped_y(self):
        cal = demo_calibration(grid=5, half_span_mm=40)
        for sample in cal['points']:
            sample['y_mm'] *= -1  # the wrong wizard interpretation
        from magtrack import save_calibration
        captures = [[Frame(i, synth_raw(x,y,noise_adc=0)) for i in range(30)]
                    for x,y in SENSOR_XY]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'cal.json'
            save_calibration(path, cal)
            args = SimpleNamespace(port='TEST', calibration=str(path),
                                   sample_seconds=1.6, max_error_mm=12)
            with patch('builtins.input', return_value=''), \
                 patch('app.connect_wait', return_value=FakePort()), \
                 patch('app.capture_frames', side_effect=captures):
                with self.assertRaisesRegex(RuntimeError,'Köşe doğrulaması'):
                    app.cmd_audit(args)

if __name__ == '__main__':
    unittest.main()
