# Data provenance

These files are retained for documented evidence or existing regression checks. They are not interchangeable calibration profiles. Coordinates are millimetres in the README's top-view convention; JSON entries store magnet-free means/noise and signed four-channel changes at 25 locations. The magnet-to-sensor height is `null` in all three supplied calibrations.

| Published file | Original relative source | Purpose |
| --- | --- | --- |
| `calibration/calibration_final.json` | `MagTrack_Uno_V4/calibration_final.json` | Latest separately named calibration found in the final V4 folder; baseline 490.8406, 495.9348, 493.5797, 493.7826 ADC |
| `calibration/report_5x5.json` | `MagTrack_Uno_V4_backup_liveopt_20261207/calibration_5x5_new.json` | Calibration matching the submitted documents: baseline 488, 494, 491, 492.0216 ADC |
| `calibration/regression_5x5.json` | `MagTrack_Uno_V3/calibration_5x5.json` | Historical fixture required by existing estimator/temporal regression thresholds; baseline 494.0072, 500, 496.9928, 498 ADC |
| `experiments/test02_static.csv` | `MagTrack_Uno_V4_backup_liveopt_20261207/test02_static.csv` | Earlier setup recording, 2,160 frames; retained as the stationary comparison source |
| `experiments/test04_new_static.csv` | `MagTrack_Uno_V4_backup_liveopt_20261207/test04_new_static.csv` | Revised setup recording, 2,780 frames; stationary intervals and movement, also needed by the live replay regression |
| `experiments/test06_live_optimized.csv` | `MagTrack_Uno_V4/tests/test06_live_optimized.csv` | Revised free-motion recording, 3,513 frames / 70.24 seconds; source of reported recorded-jump statistics |

CSV columns contain Arduino milliseconds, four ADC readings, original raw/filtered estimates, confidence, state and signal strength. They contain **no independently measured true X/Y coordinates** and no machine-readable stationary-target annotations. The four-target accuracy table is attributed to the submitted PDFs; exact interval boundaries cannot be reconstructed unambiguously from these files alone. Do not infer that all frames in files named `static` are stationary.

The report's calibration was recovered from the preserved backup because the active V4 folder no longer contained it. Only the necessary data were recovered; backup application code is excluded. JSON and CSV contents are copied byte-for-byte, without recalibration or relabeling. File checksums and source mapping are recorded in `docs/source-manifest.json`.

The report's baseline does not match `calibration_final.json`. No evidence ties the report's accuracy figures to that later calibration, and no device-wide accuracy claim is made for it. The V4 runtime is the latest available software consistent with the documented architecture; an exact binary/source hash for the physically submitted build was not supplied.
