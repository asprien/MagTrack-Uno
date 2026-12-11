# MagTrack Uno

Real-time 2D magnetic position tracking using Arduino Uno, four analog Hall-effect sensors, calibration-based position estimation and adaptive EMA filtering.

Developed at **Bursa Technical University, Electrical and Electronics Engineering**, for **EEM0207 — Electromagnetic Fields**. The submitted V4 software is preserved from the initial **v1.0.0** release.

![The actual MagTrack Uno prototype: Arduino Uno, breadboard and wooden tracking plate](assets/prototype.png)

An educational prototype for magnetic sensing and empirical planar position estimation. Calibration-point agreement and smoother output do **not** establish submillimetre workspace accuracy.

## Architecture and operating principle

![Magnetic field to Hall sensors, Uno acquisition, Python KNN, continuity and EMA, live view and CSV](assets/diagrams/architecture.svg)

The Hall effect produces a transverse voltage when current flows through a material in a perpendicular magnetic field. Each SS49E senses the local field along its sensitive axis. Python subtracts a magnet-free baseline to obtain four signed `delta_adc` values, then estimates and filters the position. The Uno only acquires and transmits measurements.

The firmware discards the first conversion after switching ADC channels, averages eight subsequent conversions and schedules a four-channel frame every 20 ms. These are nominal settings, not measured end-to-end latency. Serial format:

```text
#MAGTRACK_V1,ms,S1,S2,S3,S4
12340,488,494,491,492
```

`V1` identifies the serial protocol, independently of the software release.

## Hardware and wiring

| Component | Quantity / purpose |
| --- | --- |
| Arduino Uno R3 / ATmega328P | 1; USB-powered acquisition, default 5 V ADC reference |
| SS49E analog linear Hall-effect sensor | 4; common orientation |
| 150 nF capacitor | 4; sensor supply decoupling between 5 V and GND |
| Permanent magnet | 1; use the same magnet and pole orientation throughout calibration and tracking |
| Wooden plate | 100 × 100 mm, 4 mm thick; fixes the working surface |
| Breadboard, jumper wires, USB data cable | Interconnection and computer link |

Coordinates use a centered top view: **+X right, +Y up**. Sensor spacing is 40 mm; calibration spans ±40 mm on a plate extending to ±50 mm.

| Sensor | Uno analog input | X (mm) | Y (mm) | Physical position |
| --- | --- | ---: | ---: | --- |
| S1 | A0 | −20 | +20 | Upper left |
| S2 | A1 | +20 | +20 | Upper right |
| S3 | A2 | −20 | −20 | Lower left |
| S4 | A3 | +20 | −20 | Lower right |

![Logical wiring: S1 to A0, S2 to A1, S3 to A2, S4 to A3; shared 5 V and GND; one 150 nF capacitor across each sensor supply](assets/diagrams/wiring.svg)

C1–C4 connect across each sensor’s VCC–GND supply; repeated **5 V/GND** labels are shared nets. Firmware and existing wiring notes confirm the connections; the report confirms four **150 nF** capacitors. Check the actual SS49E package pinout before powering it. The magnet gap is unspecified.

## Build and upload the Arduino firmware

With Arduino IDE, install the **Arduino AVR Boards** package, open `firmware/magnetic_tracker_uno/magnetic_tracker_uno.ino`, select **Arduino Uno** and the connected serial port, then compile and upload. No additional Arduino libraries are needed.

Alternatively, with Arduino CLI:

```bash
arduino-cli core update-index
arduino-cli core install arduino:avr
arduino-cli compile --fqbn arduino:avr:uno firmware/magnetic_tracker_uno
arduino-cli board list
arduino-cli upload --fqbn arduino:avr:uno --port /dev/ttyACM0 firmware/magnetic_tracker_uno
```

Replace `/dev/ttyACM0` with the detected port (`/dev/ttyUSB0` or `COM3`, for example). Close other serial monitors before running Python.

## Python setup

Use **Python 3.10+**, `pyserial` for serial access, and Tkinter with a graphical desktop for the GUI. Offline algorithms and tests use the standard library. Debian/Ubuntu may need `python3-venv` and `python3-tk`.

Run commands from the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py --help
```

Windows: activate with `.venv\Scripts\Activate.ps1` and use your `COM` port. Original prompts/UI remain in Turkish; this documentation is English.

| Command | Purpose |
| --- | --- |
| `check` | Inspect baseline, noise and individual sensor responses |
| `calibrate` | Capture a baseline and the guided calibration grid |
| `audit` | Check S1–S4 physical center/channel correspondence |
| `validate` | Enter reference coordinates and export position-error measurements |
| `live` | Display serial measurements, position and tracking state |
| `demo` | Generate synthetic measurements; no hardware required |

## 25-point calibration

![100 by 100 mm plate, four sensors at plus or minus 20 mm, and 25 numbered calibration centers at 20 mm spacing](assets/diagrams/plate-calibration.svg)

Keep magnet height, polarity, mounting and magnetic surroundings fixed. Changing the magnet or geometry requires recalibration; bundled profiles are setup-specific.

1. Upload firmware; run `check` with the magnet initially 20–30 cm away, then verify S1–S4 responses when prompted.
2. Run `calibrate`. After the magnet-free baseline/noise capture, follow the numbered diagram: left to right, **top row first**, at X/Y = `−40, −20, 0, +20, +40` mm.
3. Center the magnet at each location without changing height. Enter captures/accepts; `r` retries; `q` cancels. Resolve weak-signal, saturation and orientation warnings.
4. Run the four-center `audit`, then `validate` at **unused** reference locations to assess off-grid accuracy.

```bash
python app.py check --port /dev/ttyACM0
python app.py calibrate --port /dev/ttyACM0 --grid 5 --half-span-mm 40 \
  --sample-seconds 3 --output calibration_local.json
python app.py audit --port /dev/ttyACM0 --calibration calibration_local.json
python app.py validate --port /dev/ttyACM0 --calibration calibration_local.json \
  --output validation_local.csv
```

Record a known magnet-to-sensor gap with `--height-mm`; plate thickness is not that gap. Git ignores local calibration/output files.

## Position estimation and adaptive EMA

After baseline subtraction, each channel is normalized by its calibration range (minimum: 8 ADC). **Three-neighbor KNN** compares signed signatures using Euclidean distance `d` and weights `1 / max(d, 0.0025)^1.5`; exact matches return stored coordinates.

A signal gate `max(6 ADC, 5 × maximum baseline noise standard deviation)` rejects weak signals. Rail-level values (≤2 or ≥1021 ADC) and signatures too far from calibration are rejected. `confidence` and `uncertainty_mm` describe signature ambiguity; the latter is **neither a statistical confidence interval nor a bound on real position error**. The estimator cannot extrapolate beyond the calibrated region.

Live continuity tracking holds ambiguous branch switches with low confidence and limits abrupt steps. EMA uses `filtered = previous + alpha × (accepted − previous)`. At nominal 20 ms cadence, high/low-confidence stationary gains are 0.20/0.10; supported motion uses 0.80 or 0.48–0.78, adjusted for timing. Select a five-sample median with `--filter median`.

Acquisition needs two consistent valid frames. Missing input holds the last position with low confidence for less than 160 ms, then clears it. A serial pause over 500 ms hides the marker and restarts baseline collection.

## Live tracking interface

<p align="center">
  <img src="assets/screenshots/live-tracking.png" width="420" alt="Actual documented Tkinter interface showing the recorded trajectory, low confidence, sensor ADC readings and estimated position">
</p>

*Actual documented hardware-session screenshot, extracted from the sanitized poster and also present in the report. Device path remains redacted.*

```bash
python app.py live --port /dev/ttyACM0 \
  --calibration data/calibration/report_5x5.json \
  --filter ema --show-raw --log-csv tracking.csv
```

This selects the report calibration. The later `calibration_final.json` has a different baseline; the report’s accuracy figures do not apply to it. Select profiles explicitly to match your setup; see [data provenance](data/README.md).

Remove the magnet for **three uninterrupted seconds** at startup. The temporary baseline requires stable readings close to the stored baseline and never rewrites the calibration. The GUI shows filtered position, an optional blue raw-position ring, ADC channels, confidence and tracking state. CSV logging records each processed serial frame independently of redraws, with timestamps and both position outputs; it contains no independent reference coordinates.

For a hardware-free GUI demonstration:

```bash
python app.py demo
```

![Synthetic demo replay showing the true synthetic path, raw KNN output and missing detections; not a hardware recording](assets/demo/synthetic-demo.gif)

**Synthetic only:** 500 unchanged headless-demo inputs and raw KNN outputs, rendered as a plot. This is not a Tkinter/hardware recording or latency test. Playback speed is illustrative; acceptance fails as detailed below.

## Measured prototype results

These **reported hardware results** come from the submitted [report, page 2](docs/report.pdf) and [A3 poster](docs/poster.pdf), after changing the magnet and adding the wooden plate. The privacy-sanitized documents remain in Turkish. No new physical tests were performed.

The magnet-free baseline was approximately **488, 494, 491 and 492.02 ADC**. At the four sensor centers, rounded audit errors were **0.0, 0.1, 0.0 and 0.0 mm**. These centers are also calibration locations; this is not evidence of 0.1 mm accuracy throughout the workspace.

| Fixed target (mm) | Previous setup error (mm) | Revised setup error (mm) |
| --- | ---: | ---: |
| `(0, 0)` | 26.23 | 3.13 |
| `(−20, +20)` | 0.38 | 0.04 |
| `(−10, +10)` | 18.22 | 7.57 |
| `(+30, −30)` | 2.90 | 8.02 |
| **Mean across these four targets** | **11.93** | **4.69** |

Error is the distance from each stationary interval’s mean estimate to its target. Four manually identified intervals do not constitute a workspace survey. Maximum RMS fluctuation was **1.31 mm** (spread around the mean, not accuracy). The revised setup was worse at `(+30,−30)`.

A **70.24 s** free-motion recording gave:

| Recorded quantity | Before filtering | After filtering |
| --- | ---: | ---: |
| Largest consecutive position change | 64.21 mm | 17.46 mm |
| Consecutive changes >20 mm | 142 | 0 |
| Consecutive changes >10 mm | 229 | 113 |

**64.7%** of raw estimates had low confidence. Motion had no independent true coordinates: reduced jumps show smoothness, not absolute accuracy or latency. Responses varied strongly: **302–306 ADC** over sensor centers versus **12.81 ADC** at plate center.

![Actual 25-point calibration heatmap: strongest absolute channel change in ADC counts at each recorded location](assets/data/calibration-response.svg)

Heatmap cells are `max(abs(delta_adc))` across S1–S4 from `data/calibration/report_5x5.json`. These recorded means are shown without interpolation: **ADC response, not position error or tesla**. The distinct later `calibration_final.json` is not used.

Exact stationary time windows are not encoded as target annotations in the CSVs, so the four-target errors remain attributed to the PDFs. `tools/analyze_experiments.py` reproduces the free-motion statistics from stored output columns.

## Offline verification and analysis

```bash
python -m unittest discover -s tests -v
python tools/benchmark_estimator.py
python tools/benchmark_tracking.py
python tools/benchmark_live_optimization.py
python tools/analyze_experiments.py
python app.py demo --headless
```

The initial release passed **42 offline regression tests** using historical fixtures, mocks and synthetic inputs. Runtime code and tests are unchanged by this documentation update; passing regressions does not certify hardware accuracy.

The headless dipole simulation **fails its own acceptance criterion**: **435/500 detections**, mean error **24.06 mm**, RMS error **24.44 mm**, maximum error **34.12 mm**, and **65 missed detections**. The command prints `FAIL` and exits with code **1**. The fixed dipole model cannot validate the actual magnet. Benchmark replay, leave-one-out checks and injected ADC noise are also offline analyses, separate from hardware results. See [verification details](docs/verification.md).

Firmware compiled for `arduino:avr:uno` with CLI 1.6.0 / AVR Boards 1.8.8: **2,286 bytes flash**, **196 bytes static SRAM**. Upload/electrical validation was not performed.

## Technical limitations

- Four scalar measurements can produce similar signatures at different positions; low confidence and occasional branch ambiguity remain.
- Accuracy depends on magnet height, orientation, strength, mounting, temperature, local magnetic materials and baseline drift. Bundled calibration height is unknown.
- The 5 × 5 grid has 20 mm spacing. Interpolation between locations and near boundaries is weakly constrained; the algorithm does not extrapolate beyond ±40 mm.
- Filtering can suppress real rapid motion, introduce lag or hold an incorrect position briefly. Smoother output alone is not a position-accuracy result.
- The Uno uses a 10-bit ADC and shared analog multiplexing. Weak center signals and saturation near strong fields limit usable information.
- Only a small stationary target set was reported. Free-motion reference coordinates, a workspace-wide error map, repeatability across rebuilt devices and measured end-to-end latency are unavailable.
- Original Turkish prompts, historical CLI default calibration filenames and the synthetic demo's acceptance failure are retained. Always pass `--calibration` explicitly.

## Repository layout

```text
MagTrack-Uno/
├── app.py                         # Serial workflows and Tkinter application
├── magtrack.py                    # Frame parsing, calibration, KNN, synthetic model
├── temporal_tracker.py            # Baseline, continuity, EMA/median and CSV logging
├── firmware/magnetic_tracker_uno/ # Arduino Uno sketch
├── assets/                        # Original prototype photo + documented visuals
│   ├── diagrams/                  # Architecture, wiring and plate geometry (SVG)
│   ├── screenshots/               # Extracted real interface capture
│   ├── data/                      # Real-calibration response heatmap
│   └── demo/                      # Explicitly synthetic animation
├── data/
│   ├── calibration/               # Final file and documented regression/report fixtures
│   └── experiments/               # Only recordings needed for evidence or regression
├── tests/                         # Existing offline regression suite
├── tools/                         # Standalone analysis and host syntax stub
├── docs/                          # Sanitized source PDFs, provenance and verification
├── requirements.txt
└── requirements-dev.txt
```

## Developers and academic supervision

- **Developers:** Mustafa Serdar Sökmen and Abdullah Kerem Temel
- **Academic Advisor:** Prof. Dr. Mehmet Barış Tabakçıoğlu
- **Institution:** Bursa Technical University, Electrical and Electronics Engineering
- **Course:** EEM0207 — Electromagnetic Fields

## License

Released under the [MIT License](LICENSE), with both developers’ approval. Copyright © 2026 Mustafa Serdar Sökmen and Abdullah Kerem Temel.
