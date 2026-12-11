# MagTrack Uno v1.0.0 — prepared release notes

First public-release candidate for the completed EEM0207 university prototype at Bursa Technical University.

- Arduino Uno firmware for four SS49E analog Hall-effect sensors at nominal 50 Hz.
- Python calibration, three-neighbor KNN estimation, adaptive EMA/continuity tracking, Tkinter interface and frame-level CSV logging.
- 25-point calibration data with explicit provenance, six existing regression test modules, and standalone offline analysis tools.
- English documentation, actual prototype photo, and privacy-sanitized submitted report/poster.

Verification: 42 offline regression tests passed; Uno firmware compiled using 2,286 bytes flash and 196 bytes static SRAM. No hardware was connected during preparation.

Measured source results: mean error 4.69 mm across four stationary targets; maximum stationary RMS fluctuation 1.31 mm. A 70.24 s unlabelled free-motion recording shows maximum consecutive position change reduced from 64.21 to 17.46 mm. These results do not establish workspace-wide accuracy; motion had no independent ground truth. The separate synthetic dipole demo fails acceptance (435/500 detections, 24.06 mm mean error).

Known limitations include weak/ambiguous signatures, calibration-specific behavior, filtering lag, Turkish UI prompts and unspecified calibration height. See README and verification record.

Publication and MIT licensing are pending confirmation from both developers. These notes describe a candidate, not an existing GitHub Release.
