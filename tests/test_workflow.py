"""Simulated integration tests for guided calibration/validation workflows."""
import csv
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import app
from magtrack import Frame, PositionEstimator, demo_calibration, guided_grid, load_calibration, make_grid, synth_raw


class FakePort:
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc, tb):
        return False
    def reset_input_buffer(self):
        pass


class TestWorkflow(unittest.TestCase):
    def test_complete_calibration_wizard_without_hardware(self):
        grid = guided_grid(5, 40)
        # One fake baseline capture + 25 fake fixed-position captures.
        measurements = [[Frame(i, (505, 514, 509, 516)) for i in range(30)]]
        for x, y in grid:
            value = synth_raw(x, y, noise_adc=0)
            measurements.append([Frame(i, value) for i in range(30)])
        with tempfile.TemporaryDirectory() as tmp:
            out = str(Path(tmp) / 'actual.json')
            args = SimpleNamespace(grid=5, half_span_mm=40., sample_seconds=1.6,
                                   height_mm=22., port='TEST_PORT', output=out)
            with patch('builtins.input', return_value=''), \
                 patch('app.connect_wait', return_value=FakePort()), \
                 patch('app.capture_frames', side_effect=measurements):
                app.cmd_calibrate(args)
            cal = load_calibration(out)
            self.assertEqual(len(cal['points']), 25)
            self.assertEqual(cal['baseline'], [505, 514, 509, 516])
            self.assertIsNotNone(PositionEstimator(cal).estimate(synth_raw(10, 10, noise_adc=0)).x_mm)

    def test_validate_exports_csv_without_hardware(self):
        cal = demo_calibration(grid=5)
        with tempfile.TemporaryDirectory() as tmp:
            calib_path = str(Path(tmp) / 'calibration.json')
            from magtrack import save_calibration
            save_calibration(calib_path, cal)
            out = str(Path(tmp) / 'validation.csv')
            args = SimpleNamespace(port='TEST_PORT', calibration=calib_path,
                                   output=out, sample_seconds=1.6)
            # Two hold positions, neither exactly a grid point.
            pos = ((5., -5.), (-3., 6.))
            responses = iter(['5,-5', '', '-3,6', '', 'q'])
            measurements = [[Frame(i, synth_raw(x, y, noise_adc=0)) for i in range(30)] for x, y in pos]
            with patch('builtins.input', side_effect=lambda _: next(responses)), \
                 patch('app.connect_wait', return_value=FakePort()), \
                 patch('app.capture_frames', side_effect=measurements):
                app.cmd_validate(args)
            with open(out, newline='', encoding='utf-8-sig') as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 2)
            self.assertEqual(float(rows[0]['actual_x_mm']), 5.)
            self.assertNotEqual(rows[0]['estimate_x_mm'], '')
            self.assertGreaterEqual(float(rows[0]['error_mm']), 0.)


if __name__ == '__main__':
    unittest.main()
