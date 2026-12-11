# Visual sources and interpretation

All assets are documentation. No new physical measurements were made.

| Asset | Source and method |
| --- | --- |
| `prototype.png` | Original supplied prototype photograph, preserved unchanged by this update. |
| `screenshots/live-tracking.png` | Cropped from the already sanitized `docs/poster.pdf`; the same frame is visible in `docs/report.pdf`, page 1. Contains the actual documented UI, including its low-confidence status. Existing device-path redaction is retained. No UI reconstruction or invented readings. |
| `diagrams/plate-calibration.svg` | Current `magtrack.py`: `SENSOR_XY` and `guided_grid(5, 40)`, cross-checked against report/poster geometry. Numbering is top-to-bottom, left-to-right. Plate: 100 × 100 mm; sample span: 80 × 80 mm; step: 20 mm. Plate thickness does not establish the magnet gap. |
| `diagrams/wiring.svg` | Active firmware header/pin mapping confirms S1–S4 → A0–A3, Uno 5 V and GND. Report page 1 and poster list four 150 nF capacitors. Archived project wiring notes explicitly place one capacitor across each sensor’s VCC–GND supply. Repeated power labels denote shared nets; package pin numbers/lead order are deliberately not inferred. Only the electrical mapping is taken from the archived notes; their older geometry is not used. |
| `diagrams/architecture.svg` | Current firmware, estimator and live continuity/EMA processing. Acquisition rate is nominal. Arrows distinguish measurements from the calibration JSON input. No measured latency or absolute accuracy claim. |
| `data/calibration-response.svg` | Directly calculated from `data/calibration/report_5x5.json`, the calibration matching the submitted documents. For each point: `max(abs(v) for v in delta_adc)`. Displayed values rounded to 2 decimals, positive Y at top. Color represents ADC counts, not tesla or position error. No interpolation. Does not use the distinct later `calibration_final.json`. |
| `demo/synthetic-demo.gif` | Existing headless demo: `demo_calibration(grid=5)`, `demo_trajectory(500)`, `synth_raw` with seed `20261122`, and the unchanged `PositionEstimator`. Plot rendered from these outputs, not a Tkinter recording. Every fifth sample is displayed in an illustrative 10-second loop; missing positions remain gaps. The source run has 435/500 detections and 24.06 mm mean error and fails acceptance. Shows raw KNN output, not the live EMA pipeline. |

SVGs are self-contained vector files with no scripts or external resources. Raster assets carry no EXIF or contact/location metadata; the GIF contains only its synthetic-source description. The real screenshot and the synthetic visualization are presented separately and explicitly labeled in README.
