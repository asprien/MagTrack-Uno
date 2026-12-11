# MagTrack Uno

Real-time 2D magnetic position tracking using Arduino Uno, four analog Hall-effect sensors, calibration-based position estimation and adaptive EMA filtering.

Developed at **Bursa Technical University, Electrical and Electronics Engineering**, for **EEM0207 — Electromagnetic Fields**. The completed university project was submitted with its physical prototype. This repository prepares the final available V4 software for the first public release, **v1.0.0**.

![The actual MagTrack Uno prototype: Arduino Uno, breadboard and wooden tracking plate](assets/prototype.png)

The system demonstrates magnetic field sensing and empirical position estimation on a small planar surface. It is an educational prototype: calibration-point agreement, stationary stability and free-motion jump reduction do **not** establish submillimetre accuracy across the workspace.

## Architecture and operating principle

```text
Permanent magnet moving on a fixed-height wooden surface
                         |
                  Four SS49E sensors
                         |
                 Arduino Uno A0–A3
          10-bit ADC, 8-sample channel averaging
                         |
             USB serial: 115200 baud, ~50 Hz
                         |
             Python: baseline subtraction
                         |
           Calibrated, normalized 3-neighbor KNN
                         |
        Confidence checks + temporal continuity + EMA
                         |
               Tkinter live view / CSV log
```

The Hall effect produces a transverse voltage when current flows through a material in a perpendicular magnetic field. The analog SS49E sensors respond to the local field component along their sensitive axes. Their voltages also contain an offset; the software subtracts a magnet-free baseline to obtain four signed `delta_adc` values. The Uno sends measurements only; position estimation and filtering run on the computer.

The firmware discards the first ADC conversion after switching channels and averages eight subsequent conversions. It schedules one four-channel frame every 20 ms. These are nominal acquisition settings, not measured end-to-end latency. Startup header and data format:

```text
#MAGTRACK_V1,ms,S1,S2,S3,S4
12340,488,494,491,492
```

The firmware's `V1` protocol label is independent of the V4 Python source lineage and the repository release number.

## Hardware and wiring

| Component | Quantity / purpose |
| --- | --- |
| Arduino Uno R3 / ATmega328P | 1; USB-powered acquisition, default 5 V ADC reference |
| SS49E analog linear Hall-effect sensor | 4; common orientation |
| 150 nF capacitor | 4; sensor supply decoupling between 5 V and GND |
| Permanent magnet | 1; use the same magnet and pole orientation throughout calibration and tracking |
| Wooden plate | 100 × 100 mm, 4 mm thick; fixes the working surface |
| Breadboard, jumper wires, USB data cable | Interconnection and computer link |

Top view: origin at plate center, **+X right, +Y up**. The four sensors form a 40 × 40 mm square. The calibration centers span 80 × 80 mm; the plate edges are at ±50 mm.

| Sensor | Uno analog input | X (mm) | Y (mm) | Physical position |
| --- | --- | ---: | ---: | --- |
| S1 | A0 | −20 | +20 | Upper left |
| S2 | A1 | +20 | +20 | Upper right |
| S3 | A2 | −20 | −20 | Lower left |
| S4 | A3 | +20 | −20 | Lower right |

Connect every sensor's supply to **5 V**, ground to **GND**, and output to its assigned analog input. Place one decoupling capacitor across each sensor's supply. Check the exact SS49E package pinout against the datasheet for the purchased part before powering it; lead order should not be inferred from this photograph. The plate thickness is not a measurement of the magnet-to-sensor gap; that gap is unspecified in the supplied calibration files.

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

Replace `/dev/ttyACM0` with the detected port, for example `/dev/ttyUSB0` or `COM3`. Close other serial monitors before opening the Python application. Compilation was verified with Arduino CLI 1.6.0 and Arduino AVR Boards 1.8.8; upload was not attempted during publication preparation.

## Python setup

Use **Python 3.10 or newer**. The serial connection needs `pyserial`; algorithms, offline tests and analysis otherwise use the standard library. The GUI needs Tkinter and a graphical desktop. On Debian/Ubuntu, install `python3-venv` and `python3-tk` if they are missing.

Run commands from the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py --help
```

On Windows, activate with `.venv\Scripts\Activate.ps1` in PowerShell, use `python`, and substitute the correct `COM` port. The original application prompts and interface remain in Turkish; the documentation is in English. English summaries of the commands are given below.

| Command | Purpose |
| --- | --- |
| `check` | Inspect baseline, noise and individual sensor responses |
| `calibrate` | Capture a baseline and the guided calibration grid |
| `audit` | Check S1–S4 physical center/channel correspondence |
| `validate` | Enter reference coordinates and export position-error measurements |
| `live` | Display serial measurements, position and tracking state |
| `demo` | Generate synthetic measurements; no hardware required |

## 25-point calibration

Keep the magnet height, pole facing the sensors, sensor mounting and nearby magnetic environment fixed. A different magnet or geometry requires a new calibration. The bundled files are records and test fixtures, not universal sensor settings.

1. Upload the firmware and run the connection check with the magnet initially at least 20–30 cm away. Move it near S1, S2, S3 and S4 when prompted and verify the expected channel responds.
2. Run the calibration command. The wizard first captures the magnet-free mean and channel noise, then visits 25 positions in reading order: left to right, **top row first**.
3. Use X/Y values `−40, −20, 0, +20, +40` mm, spaced 20 mm apart. Point 1 is `(−40,+40)`, point 13 is `(0,0)`, and point 25 is `(+40,−40)`. Sensor centers are points 7, 9, 17 and 19.
4. Center the magnet on each marked location at the same height. Press Enter to capture, then Enter to accept, `r` to retry or `q` to cancel. Resolve weak-signal, saturation and channel/orientation warnings before proceeding.
5. Run the four-center audit and independently validate positions that were **not** used for calibration. Calibration replay alone does not measure off-grid accuracy.

```bash
python app.py check --port /dev/ttyACM0
python app.py calibrate --port /dev/ttyACM0 --grid 5 --half-span-mm 40 \
  --sample-seconds 3 --output calibration_local.json
python app.py audit --port /dev/ttyACM0 --calibration calibration_local.json
python app.py validate --port /dev/ttyACM0 --calibration calibration_local.json \
  --output validation_local.csv
```

If the physical magnet-to-sensor gap is known, record it with `--height-mm`; no value is inferred from the plate thickness. Local calibration and output files are ignored by Git.

## Position estimation and adaptive EMA

The estimator subtracts the stored baseline and normalizes each channel by its calibration range (minimum scale: 8 ADC). It compares the resulting four-dimensional signed signature with the recorded signatures. The default **KNN uses three neighbors**, normalized Euclidean distance `d`, and weights `1 / max(d, 0.0025)^1.5`. Exact signature matches return the recorded coordinate; other matches give weighted interpolation.

A signal gate `max(6 ADC, 5 × maximum baseline noise standard deviation)` rejects weak signals. Rail-level values (≤2 or ≥1021 ADC) and signatures too far from calibration are rejected. `confidence` and `uncertainty_mm` describe signature ambiguity; the latter is **neither a statistical confidence interval nor a bound on real position error**. The estimator cannot extrapolate beyond the calibrated region.

Live mode enables the existing continuity tracker. It uses recent motion and ADC changes to hold ambiguous branch switches with low confidence and limit abrupt steps. Its motion-adaptive EMA follows `filtered = previous + alpha × (accepted − previous)`. At nominal 20 ms cadence, stationary gains are 0.20 for high confidence and 0.10 for low confidence; supported motion uses larger gains (0.80 for high confidence, 0.48–0.78 for low confidence), adjusted for frame timing. A five-sample median is selectable with `--filter median`. The standalone tracker also retains its earlier time-constant EMA configuration for offline regression comparisons.

Initial acquisition requires two consistent valid frames. Missing measurements can hold the last position with low confidence for less than 160 ms, then clear it. A serial pause over 500 ms hides the marker and restarts the live baseline process. These heuristics improve continuity; they cannot recover unique coordinates from ambiguous magnetic signatures.

## Live tracking interface

```bash
python app.py live --port /dev/ttyACM0 \
  --calibration data/calibration/report_5x5.json \
  --filter ema --show-raw --log-csv tracking.csv
```

The example selects the calibration used in the submitted experiment documentation. `data/calibration/calibration_final.json` is the latest separately named calibration in the V4 folder; its baseline differs, so the report's accuracy figures must not be attributed to that file. Select it explicitly only when it matches the physical setup. See [data provenance](data/README.md).

At startup, remove the magnet for **three uninterrupted seconds**. The application collects a temporary baseline only when readings remain close to the stored baseline and stable; the calibration file is not rewritten. The view shows the plate, sensor positions, filtered marker, optional blue raw-position ring, channel values, confidence and tracking status. CSV logging records every processed serial frame independently of GUI redraws, including Arduino timestamps, four ADC channels, raw and filtered coordinates, confidence and state. Logging does not provide independent reference coordinates.

For a hardware-free GUI demonstration:

```bash
python app.py demo
```

Synthetic mode is explicitly labeled in the application and does not demonstrate physical accuracy.

## Measured prototype results

The following are **reported real-hardware results** from the submitted [report, page 2](docs/report.pdf) and [A3 poster](docs/poster.pdf), after changing the magnet and adding the wooden plate. The documents remain in their original Turkish, with personal identifiers and local paths removed. No new physical tests were performed for this release preparation.

The magnet-free baseline was approximately **488, 494, 491 and 492.02 ADC**. At the four sensor centers, rounded audit errors were **0.0, 0.1, 0.0 and 0.0 mm**. These centers are also calibration locations; this is not evidence of 0.1 mm accuracy throughout the workspace.

| Fixed target (mm) | Previous setup error (mm) | Revised setup error (mm) |
| --- | ---: | ---: |
| `(0, 0)` | 26.23 | 3.13 |
| `(−20, +20)` | 0.38 | 0.04 |
| `(−10, +10)` | 18.22 | 7.57 |
| `(+30, −30)` | 2.90 | 8.02 |
| **Mean across these four targets** | **11.93** | **4.69** |

Here, error is the distance between a stationary interval's mean estimated coordinate and its target. These four manually identified stationary intervals are a small evaluation set, not a uniform workspace survey. The maximum RMS position fluctuation among the four stationary intervals was **1.31 mm**; RMS fluctuation measures spread around the mean, not target accuracy. The revised setup was worse at `(+30,−30)`.

A **70.24 s** free-motion recording gave:

| Recorded quantity | Before filtering | After filtering |
| --- | ---: | ---: |
| Largest consecutive position change | 64.21 mm | 17.46 mm |
| Consecutive changes >20 mm | 142 | 0 |
| Consecutive changes >10 mm | 229 | 113 |

**64.7%** of raw estimates had low confidence. No independent true coordinates were recorded during free movement. Reduced jumps demonstrate smoother output and must not be reported as improved absolute tracking accuracy or measured latency. The strongest measured response was approximately **302–306 ADC** at sensor centers versus **12.81 ADC** at the plate center, illustrating strong spatial variation in signal strength.

The report supplies the four-target results; their exact manually selected time windows are not encoded as machine-readable ground-truth annotations. The retained CSVs preserve evidence without inventing reference labels. `tools/analyze_experiments.py` reproduces free-motion statistics from the stored output columns.

## Offline verification and analysis

```bash
python -m unittest discover -s tests -v
python tools/benchmark_estimator.py
python tools/benchmark_tracking.py
python tools/benchmark_live_optimization.py
python tools/analyze_experiments.py
python app.py demo --headless
```

The prepared tree passes **42 existing offline regression tests** using historical calibration fixtures and mocked/synthetic serial inputs. Only test-data paths were adjusted; runtime firmware, estimator, filter and UI code were copied unchanged from V4. The checks cover parsing, geometry/orientation, calibration workflows, recorded-data replay, filtering, acquisition/loss and startup baseline logic. Passing regression tests does not certify the latest calibration or hardware accuracy.

The headless dipole simulation **fails its own acceptance criterion**: **435/500 detections**, mean error **24.06 mm**, RMS error **24.44 mm**, maximum error **34.12 mm**, and **65 missed detections**. The command currently prints `FAIL` while returning exit code 0; inspect the reported result. The fixed dipole model is synthetic and does not model the actual magnet sufficiently to validate the prototype. Calibration replay, leave-one-out checks and injected ADC noise from the benchmark tools are also offline analyses, separate from the measured results above. See [verification details](docs/verification.md).

Firmware compilation for `arduino:avr:uno` succeeded: **2,286 bytes flash**, **196 bytes static SRAM**. Compilation does not replace upload, electrical checks or physical validation.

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
├── assets/prototype.png           # Actual prototype, original resolution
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

**Developers:** Mustafa Serdar Sökmen and Abdullah Kerem Temel

**Academic Advisor:** Prof. Dr. Mehmet Barış Tabakçıoğlu

**Institution:** Bursa Technical University, Electrical and Electronics Engineering

**Course:** EEM0207 — Electromagnetic Fields

## Licensing and publication status

MIT licensing requires confirmation from **both developers**. No license has been added and public publication is pending that confirmation. Until a license is granted, this preparation does not grant open-source reuse permissions.
