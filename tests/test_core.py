import json
import math
import random
import tempfile
import unittest
from pathlib import Path

from magtrack import (
    Frame, PositionEstimator, create_calibration, demo_calibration, demo_trajectory,
    dipole_z_signature, load_calibration, make_grid, mean_channels, parse_frame,
    save_calibration, stdev_channels, synth_raw,
)


class TestProtocol(unittest.TestCase):
    def test_valid_and_header(self):
        self.assertEqual(parse_frame('1500,512,513,514,515\r\n'), Frame(1500, (512, 513, 514, 515)))
        self.assertIsNone(parse_frame('#MAGTRACK_V1,ms,S1,S2,S3,S4'))
        self.assertIsNone(parse_frame(''))
        self.assertIsNone(parse_frame('broken'))

    def test_reject_corrupt(self):
        for line in ['12,3,4,5', '12,3,4,5,1024', '12,3,4,5,-1', '-1,2,3,4,5',
                     '4,1,2,3,no', '4,1,2,3,4,5', '1.2,3,4,5,6', b'\xff']:
            with self.subTest(line=line):
                self.assertIsNone(parse_frame(line))

    def test_zero_and_wrap_timestamp(self):
        self.assertEqual(parse_frame('0,0,0,1023,1023').ms, 0)
        self.assertEqual(parse_frame('4294967295,1,2,3,4').ms, 0xFFFFFFFF)
        self.assertIsNone(parse_frame('4294967296,1,2,3,4'))

    def test_channel_stats(self):
        frames = [Frame(1, (10, 20, 30, 40)), Frame(2, (12, 22, 32, 42))]
        self.assertEqual(mean_channels(frames), [11, 21, 31, 41])
        self.assertGreater(stdev_channels(frames)[0], 1.0)
        with self.assertRaises(ValueError):
            mean_channels([])


class TestCalibration(unittest.TestCase):
    def test_grid_order(self):
        self.assertEqual(make_grid(3, 15.0)[0], (-15.0, -15.0))
        self.assertEqual(make_grid(3, 15.0)[-1], (15.0, 15.0))
        self.assertEqual(make_grid(3, 15.0)[4], (0.0, 0.0))
        self.assertEqual(len(make_grid(5, 15.0)), 25)
        with self.assertRaises(ValueError):
            make_grid(1, 0)

    def test_calibration_json(self):
        cal = demo_calibration()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'calibration.json'
            save_calibration(path, cal)
            actual = load_calibration(path)
            self.assertEqual(actual, cal)
            path.write_text('{}', encoding='utf-8')
            with self.assertRaises(ValueError):
                load_calibration(path)

    def test_zero_magnet_refuses_position(self):
        est = PositionEstimator(demo_calibration()).estimate((505, 514, 509, 516))
        self.assertIsNone(est.x_mm)
        self.assertEqual(est.status, 'Mıknatıs algılanmadı')

    def test_saturation_refuses_position(self):
        est = PositionEstimator(demo_calibration()).estimate((1023, 514, 509, 516))
        self.assertIsNone(est.x_mm)
        self.assertIn('ADC', est.status)

    def test_calibration_points_are_exact(self):
        cal = demo_calibration()
        est = PositionEstimator(cal)
        # The signal gate can reject weak synthetic calibration signatures.
        for p in cal['points']:
            raw = [x + y for x, y in zip(cal['baseline'], p['delta_adc'])]
            result = est.estimate(raw)
            if max(abs(value) for value in p['delta_adc']) < est.signal_gate:
                self.assertIsNone(result.x_mm)
                continue
            self.assertIsNotNone(result.x_mm)
            self.assertLess(math.dist((result.x_mm, result.y_mm), (p['x_mm'], p['y_mm'])), 0.01)

    def test_synthetic_trajectory_is_bounded_and_reproducible(self):
        cal = demo_calibration()
        est = PositionEstimator(cal)
        rng = random.Random(20261122)
        errors = []
        for x, y in demo_trajectory(500):
            result = est.estimate(synth_raw(x, y, rng))
            if result.x_mm is None:
                continue
            self.assertLessEqual(abs(result.x_mm), 40.0)
            self.assertLessEqual(abs(result.y_mm), 40.0)
            errors.append(math.dist((x, y), (result.x_mm, result.y_mm)))
        self.assertEqual(len(errors), 435)
        self.assertLess(sum(errors) / len(errors), 25.0)

    def test_distinct_sensors_respond_to_movement(self):
        at_s1 = dipole_z_signature(-15, 15)
        at_s4 = dipole_z_signature(15, -15)
        self.assertGreater(at_s1[0], at_s1[3])
        self.assertGreater(at_s4[3], at_s4[0])


if __name__ == '__main__':
    unittest.main()
