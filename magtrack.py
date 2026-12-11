"""Core algorithms for Arduino Uno four-Hall magnetic position tracking.

No external Python dependencies. All coordinates are *millimetres* relative
 to the centre of the four-sensor square. X right, Y up, viewed from above.
A calibration is valid only at the same magnet height, face/polarity, sensor
configuration and local magnetic environment as in the calibration session.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
import random
import statistics
from pathlib import Path


@dataclass(frozen=True)
class Frame:
    ms: int
    raw: tuple[int, int, int, int]


def parse_frame(line: str | bytes) -> Frame | None:
    """Parse firmware CSV, returning None for headers, truncated or bad lines."""
    if isinstance(line, bytes):
        try:
            line = line.decode("ascii")
        except UnicodeDecodeError:
            return None
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    tokens = line.split(",")
    if len(tokens) != 5:
        return None
    try:
        timestamp, *channels = [int(token.strip()) for token in tokens]
    except ValueError:
        return None
    if not (0 <= timestamp <= 0xFFFFFFFF):
        return None
    if any(v < 0 or v > 1023 for v in channels):
        return None
    return Frame(timestamp, tuple(channels))


def mean_channels(frames: list[Frame]) -> list[float]:
    if not frames:
        raise ValueError("En az bir ölçüm gerekiyor.")
    return [statistics.fmean(frame.raw[i] for frame in frames) for i in range(4)]


def stdev_channels(frames: list[Frame]) -> list[float]:
    if len(frames) < 2:
        return [0.0] * 4
    return [statistics.stdev(frame.raw[i] for frame in frames) for i in range(4)]


def make_grid(grid_size: int = 3, half_span_mm: float = 15.0) -> list[tuple[float, float]]:
    if grid_size < 2 or grid_size > 11 or half_span_mm <= 0:
        raise ValueError("grid 2..11 ve half_span_mm > 0 olmalı")
    step = 2.0 * half_span_mm / (grid_size - 1)
    # Bottom-to-top rows, left-to-right columns, viewed from ABOVE.
    return [(-half_span_mm + col * step, -half_span_mm + row * step)
            for row in range(grid_size) for col in range(grid_size)]


# Fixed physical channel-to-coordinate assignment (top view, X right, Y up).
SENSOR_XY = [(-20.0, 20.0), (20.0, 20.0), (-20.0, -20.0), (20.0, -20.0)]


def sensor_index_at(x_mm: float, y_mm: float, tolerance_mm: float = 0.01) -> int | None:
    """Which actual channel (0..3) must dominate at a sensor's physical centre?"""
    for i, (sx, sy) in enumerate(SENSOR_XY):
        if abs(x_mm - sx) <= tolerance_mm and abs(y_mm - sy) <= tolerance_mm:
            return i
    return None


def sensor_sample_warning(x_mm: float, y_mm: float, delta: list[float]) -> str | None:
    """Detect flipped/mis-labelled wizard coordinates on the four sensor centres.

    Requires a convincing response in the *wrong* channel, not merely noise
    or a polarity reversal. Used during calibration before saving any file.
    """
    expected = sensor_index_at(x_mm, y_mm)
    if expected is None:
        return None
    dominant = max(range(4), key=lambda i: abs(delta[i]))
    if dominant != expected and abs(delta[dominant]) >= max(12.0, 1.6 * abs(delta[expected])):
        return (f"X={x_mm:+g}, Y={y_mm:+g}: bu nokta S{expected+1}'in MERKEZİ, "
                f"ama S{dominant+1} daha güçlü tepki veriyor. "
                "Mıknatısın konumunu ve S1/S2/S3/S4 etiketlerini kontrol edin.")
    return None


def guided_grid(grid_size: int, half_span_mm: float) -> list[tuple[float, float]]:
    """Human-friendly read order: top-left to top-right, then next row."""
    return sorted(make_grid(grid_size, half_span_mm), key=lambda xy: (-xy[1], xy[0]))


def create_calibration(baseline: list[float], noise: list[float],
                       positions: list[tuple[float, float]],
                       measurements: list[list[float]],
                       half_span_mm: float = 15.0, height_mm: float | None = None) -> dict:
    if len(baseline) != 4 or len(noise) != 4 or len(positions) != len(measurements) or len(positions) < 4:
        raise ValueError("Eksik veya tutarsız kalibrasyon verisi")
    if any(len(measurement) != 4 for measurement in measurements):
        raise ValueError("Her ölçüm 4 kanal içermeli")
    return {
        "version": 1,
        "units": "mm",
        "geometry": {"sensor_positions_mm": [list(point) for point in SENSOR_XY],
                     "half_span_mm": half_span_mm,
                     "magnet_height_mm": height_mm},
        "baseline": [round(v, 4) for v in baseline],
        "baseline_noise_std": [round(v, 4) for v in noise],
        "points": [
            {"x_mm": round(x, 4), "y_mm": round(y, 4),
             "delta_adc": [round(m - b, 4) for m, b in zip(mes, baseline)]}
            for (x, y), mes in zip(positions, measurements)
        ]
    }


def load_calibration(path: str | Path) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        cal = json.load(fh)
    if cal.get("version") != 1 or len(cal.get("baseline", [])) != 4 or len(cal.get("points", [])) < 4:
        raise ValueError("Geçersiz kalibrasyon dosyası veya sürümü")
    if any(len(p.get("delta_adc", [])) != 4 for p in cal["points"]):
        raise ValueError("Geçersiz sensör ölçümü")
    if cal.get("geometry", {}).get("sensor_positions_mm") != [list(p) for p in SENSOR_XY]:
        raise ValueError("Kalibrasyon eski sensör geometrisine ait. 5x5 / ±40 mm yeniden kalibre edin.")
    return cal


def save_calibration(path: str | Path, cal: dict) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(cal, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


@dataclass(frozen=True)
class Estimate:
    x_mm: float | None
    y_mm: float | None
    status: str
    signal_adc: float
    nearest_distance: float | None = None
    confidence: str = "none"
    uncertainty_mm: float | None = None


class PositionEstimator:
    """Calibration KNN in signed, normalized 4-channel magnetic signatures.

    Empirical interpolation; NOT an absolute position sensor or a guaranteed
    mm-accuracy solver. Use a fixed magnet height and polarity.
    """
    def __init__(self, cal: dict, k: int = 3):
        if len(cal.get("baseline", [])) != 4 or len(cal.get("points", [])) < 4:
            raise ValueError("Önce geçerli bir kalibrasyon oluşturun")
        self.cal = cal
        self.k = k
        self.baseline = [float(v) for v in cal["baseline"]]
        self.noise = [float(v) for v in cal.get("baseline_noise_std", [0] * 4)]
        self.samples = [(float(p["x_mm"]), float(p["y_mm"]), [float(v) for v in p["delta_adc"]])
                        for p in cal["points"]]
        self.scales = [max(8., max(p[2][j] for p in self.samples) - min(p[2][j] for p in self.samples))
                       for j in range(4)]
        # In the worst case, per-channel noise is very high: do not claim a detection.
        self.signal_gate = max(6.0, 5.0 * max(self.noise))
        self.max_span = float(cal.get("geometry", {}).get("half_span_mm", 15.0))
        # A four-channel perturbation of 5 ADC is about 0.025 in this
        # calibration's normalized metric. This is an ambiguity probe, not a
        # measured noise estimate or a statistical confidence interval.
        self.ambiguity_radius = 0.025
        self.position_resolution = min((
            math.dist(a[:2], b[:2]) for i, a in enumerate(self.samples)
            for b in self.samples[i + 1:] if a[:2] != b[:2]
        ), default=0.0) / 2.0

    def estimate(self, raw: tuple[int, int, int, int] | list[float]) -> Estimate:
        delta = [float(value) - self.baseline[i] for i, value in enumerate(raw)]
        strength = max(map(abs, delta))
        if strength < self.signal_gate:
            return Estimate(None, None, "Mıknatıs algılanmadı", strength)
        # Absolute rail values indicate a broken wire or dangerously saturated measurement.
        if any(v <= 2 or v >= 1021 for v in raw):
            return Estimate(None, None, "ADC sınırda: bağlantıyı/mesafeyi kontrol et", strength)

        distances = []
        for x, y, sample in self.samples:
            d = math.sqrt(sum(((a - b) / s) ** 2 for a, b, s in zip(delta, sample, self.scales)))
            distances.append((d, x, y))
        distances.sort()
        nearest = distances[0][0]
        if nearest < 1e-9:
            _, x, y = distances[0]
        else:
            # The old 0.025 floor flattened all distances within roughly
            # 11 ADC per channel. Keep close matches dominant without using
            # a discontinuous nearest-neighbor position.
            neighbors = distances[:min(self.k, len(distances))]
            weights = [1 / max(d, 0.0025) ** 1.5 for d, _, _ in neighbors]
            x = sum(w * item[1] for w, item in zip(weights, neighbors)) / sum(weights)
            y = sum(w * item[2] for w, item in zip(weights, neighbors)) / sum(weights)
        # Far from calibrated signatures: report approximate value but explicitly warn.
        status = "Kalibrasyon noktası" if nearest < 1e-9 else "Tahmini konum"
        # A KNN interpolator cannot extrapolate outside its measured area.
        # Do NOT present an apparently valid inner position for signatures
        # that are too unlike every measured point.
        if nearest > 0.65:
            return Estimate(None, None, "Kalibrasyonla uyuşmayan ölçüm", strength, nearest)
        candidates = [(cx, cy) for d, cx, cy in distances
                      if d <= nearest + self.ambiguity_radius]
        uncertainty = max(self.position_resolution,
                          *(math.dist((x, y), point) for point in candidates))
        confidence = "low" if uncertainty > 15.0 or nearest > 0.35 else "high"
        if nearest > 0.35:
            status = "Düşük güven: kalibrasyon ara noktası gerekebilir"
        if abs(x) > 0.90 * self.max_span or abs(y) > 0.90 * self.max_span:
            status = "Kalibrasyon sınırında: dışarıda güvenilmez"
        if uncertainty > 15.0:
            status = "Düşük güven: benzer manyetik imzalar"
        return Estimate(x, y, status, strength, nearest, confidence, uncertainty)


# Synthetic test model: vertical dipole Bz, sensor centres as mounted in guide.
# No promise of identical characteristics for a real magnet or Hall sensors.
SIMULATED_OFFSET = (505.0, 514.0, 509.0, 516.0)


def dipole_z_signature(x_mm: float, y_mm: float, height_mm: float = 22.0,
                       intensity: float = 500000.0) -> list[float]:
    if height_mm <= 0:
        raise ValueError("height_mm pozitif olmalı")
    output = []
    for sx, sy in SENSOR_XY:
        r2 = (x_mm - sx) ** 2 + (y_mm - sy) ** 2 + height_mm ** 2
        output.append(intensity * (3.0 * height_mm ** 2 / r2 - 1.0) / (r2 ** 1.5))
    return output


def synth_raw(x_mm: float | None, y_mm: float | None,
              rng: random.Random | None = None, noise_adc: float = 0.8,
              height_mm: float = 22.0) -> tuple[int, int, int, int]:
    rng = rng or random.Random(0)
    delta = [0.0] * 4 if x_mm is None or y_mm is None else dipole_z_signature(x_mm, y_mm, height_mm)
    return tuple(max(0, min(1023, round(o + d + rng.gauss(0, noise_adc))))
                 for o, d in zip(SIMULATED_OFFSET, delta))


def demo_calibration(grid: int = 5, half_span_mm: float = 40.0,
                     height_mm: float = 22.0) -> dict:
    positions = make_grid(grid, half_span_mm)
    measurements = [[b + d for b, d in zip(SIMULATED_OFFSET, dipole_z_signature(x, y, height_mm))]
                    for x, y in positions]
    return create_calibration(list(SIMULATED_OFFSET), [1.0] * 4, positions, measurements,
                              half_span_mm, height_mm)


def demo_trajectory(n: int = 300):
    for i in range(n):
        t = 2.0 * math.pi * i / max(1, n - 1)
        yield (12.0 * math.sin(t), 12.0 * math.sin(2 * t) / 1.2)
