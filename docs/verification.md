# Verification record

Publication preparation date: 2026-12-11. No Arduino was connected. No physical measurement, upload or recalibration was performed.

## Source selection and scope

The initial working folder contained V3. Its sibling `MagTrack_Uno_V4` contains the latest available runtime and matches the report/poster architecture: three-neighbor KNN, continuity-aware adaptive EMA, three-second startup baseline, raw/filtered logging and UI. V3 firmware and V4 firmware are identical. The exact submitted build cannot be independently authenticated because no submission hash or release record was supplied.

`app.py`, `magtrack.py`, `temporal_tracker.py`, `requirements.txt` and the Uno sketch were copied byte-for-byte from V4. No estimator, filter or interface behavior was changed. Existing tests only received fixture-path adjustments. Analysis tools now compare configurations of the current implementation without requiring old sibling source folders; these are not historical-version comparisons. One recording-summary tool was added for documentation verification.

Unused V2/V3 application copies, the V4 backup source, caches, generic `tracking.csv` files, unrelated early recordings, `test03_center.csv`, build products and private sanitization scratch files are excluded. The historical calibration is retained solely because current regression assertions depend on it.

## Regression tests

Environment: Python 3.14.4; standard-library `unittest`.

```bash
python -m unittest discover -s tests -v
```

Result: **42 tests passed**, six existing test modules. Parsing, geometry, calibration/validation workflows, estimator replay/ambiguity, temporal state transitions, CSV logging, baseline collection and recorded ADC replay are covered. Serial interactions are mocked. This does not verify serial hardware, physical positions, the GUI display or all calibration files.

The untouched V4 source tree initially ran 19 tests and reported three class-setup errors because `calibration_5x5.json`, `calibration_5x5_new.json` and `test04_new_static.csv` were absent from that folder. The publication layout restores those exact historical/report fixtures under `data/` and adjusts test paths; thresholds and assertions are unchanged. Missing fixture errors are packaging issues, not evidence of algorithm correctness or failure.

## Firmware

```bash
arduino-cli compile --fqbn arduino:avr:uno firmware/magnetic_tracker_uno
```

Result: success with Arduino CLI 1.6.0 / Arduino AVR Boards 1.8.8. Flash: **2,286 / 32,256 bytes**. Static SRAM: **196 / 2,048 bytes**. A real Uno upload and electrical checks remain unperformed. `tools/arduino_stub.h` is only a retained host-side syntax aid, not an Arduino core.

## Offline analyses

All four tools run independently from the repository root, without hardware or archived source code:

| Tool | Dataset / configuration | Selected output |
| --- | --- | --- |
| `benchmark_estimator.py` | Historical regression calibration; current KNN3 | Integer calibration replay max 2.62 mm; leave-one-out found 21/25; mean error 24.79 mm on 21 non-sensor-center cases |
| `benchmark_estimator.py` | Same fixture; synthetic ±1/±2/±5 ADC | Max position change 8.19 / 17.14 / 39.75 mm |
| `benchmark_tracking.py` | Historical fixture; synthetic ±1 ADC, 50 Hz; basic configuration | Worst stationary RMS raw/median/EMA 2.12 / 1.52 / 0.63 mm; these are spread, not accuracy |
| `benchmark_live_optimization.py` | Report calibration; synthetic ±1 ADC, basic/continuity configurations | Worst stationary RMS 0.68 / 0.55 mm; synthetic input step reaches 90% after 40 ms in both modes |
| `analyze_experiments.py` | Existing free-motion output columns | Reproduces report/poster recording statistics below |

The basic tracker configuration is retained for diagnostics. Live mode enables continuity; results from basic mode must not be presented as live-default performance. Reprocessing earlier ADC recordings with current configurations is an offline replay, not a new hardware measurement.

## Synthetic demo: acceptance failure

```bash
python app.py demo --headless
```

The unchanged demo prints **FAIL**: **435/500** detections, mean **24.06 mm**, RMS **24.44 mm**, max **34.12 mm**, **65** undetected samples. It currently returns process exit code **0**, so the printed acceptance result matters. The fixed dipole model uses a synthetic 22 mm height; this is not a measured prototype gap. Passing unit tests only confirms their stated regression criteria; it does not override this failed synthetic acceptance test.

## Stored hardware recording check

`test06_live_optimized.csv` has 3,513 frames covering 70.24 s. Analysis uses stored output columns and only pairs of adjacent valid original frames; it does not bridge missing positions.

| Metric | Raw | Filtered |
| --- | ---: | ---: |
| Valid position frames | 2,229 | 2,251 |
| Adjacent valid pairs | 2,219 | 2,249 |
| Largest consecutive change (mm) | 64.21 | 17.46 |
| Changes >10 mm | 229 | 113 |
| Changes >20 mm | 142 | 0 |

Low-confidence raw estimates: **1,443 / 2,229 = 64.7%**. No true trajectory was recorded. These figures measure output transitions, not position accuracy.

The report/poster four-target mean error of 4.69 mm, maximum stationary RMS spread of 1.31 mm, and rounded sensor-center errors are reported source results; exact stationary interval annotations are unavailable. They are not recalculated or expanded into a workspace accuracy guarantee.

## Privacy and publication gate

The public candidate excludes student numbers, personal email/telephone details, credentials and computer-specific absolute file paths. Authorized developer/advisor names and institutional attribution are retained. The original-resolution prototype PNG has no EXIF or other metadata and preserves its pixels. Source files contain generic serial-device examples; these are connection examples rather than personal filesystem paths.

Both source PDFs were visually inspected and rebuilt from sanitized 220 dpi RGB page images, removing student identifiers and screenshot device paths. The fresh PDFs contain no original hidden text, OCR, embedded files, annotations, links or metadata. All three output pages were visually reviewed. They retain the original Turkish visual presentation; privacy copies intentionally have no searchable text layer.

GitHub CLI authentication and read access were checked. GitHub API identifies the active principal as `asprien`; CLI's local credential entry retains another label. No credential value is included in this repository. On 2026-12-11, the user explicitly confirmed that both Mustafa Serdar Sökmen and Abdullah Kerem Temel approve MIT licensing and public GitHub publication. The MIT license was added after that confirmation. Repository creation, push and release publication are authorized by that confirmation and the original request.
