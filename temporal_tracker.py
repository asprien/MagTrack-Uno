"""Stateful tracking after PositionEstimator; no hardware or GUI dependency."""
from __future__ import annotations

from collections import deque
import csv
from dataclasses import dataclass
import math
import statistics

from magtrack import Estimate, Frame


@dataclass(frozen=True)
class TrackResult:
    ms: int
    raw_x_mm: float | None
    raw_y_mm: float | None
    x_mm: float | None
    y_mm: float | None
    confidence: str
    state: str
    signal_adc: float
    raw_confidence: str
    raw_status: str


class MedianPositionFilter:
    def __init__(self, length: int = 5):
        self.values = deque(maxlen=length)

    def reset(self, point):
        self.values.clear()
        self.values.append(point)
        return point

    def update(self, point, confidence, dt_s):
        self.values.append(point)
        return (statistics.median(p[0] for p in self.values),
                statistics.median(p[1] for p in self.values))


class AdaptiveEMAFilter:
    def __init__(self):
        self.position = None

    def reset(self, point):
        self.position = point
        return point

    def update(self, point, confidence, dt_s):
        if self.position is None:
            return self.reset(point)
        displacement = math.dist(self.position, point)
        moving = displacement >= 2.0
        tau = (0.10 if moving else 0.25) if confidence == "low" else (0.05 if moving else 0.10)
        alpha = 1.0 - math.exp(-min(dt_s, 0.2) / tau)
        self.position = tuple(a + alpha * (b - a) for a, b in zip(self.position, point))
        return self.position


class MotionEMAFilter:
    """Small stationary gain, larger gain when ADC and direction support motion."""
    def __init__(self):
        self.position = None

    def reset(self, point):
        self.position = point
        return point

    def update(self, point, confidence, dt_s, *, adc_step=0.0, moving=False):
        if self.position is None:
            return self.reset(point)
        if moving:
            alpha = 0.80 if confidence == "high" else min(0.78, 0.48 + 0.015 * adc_step)
        else:
            alpha = 0.20 if confidence == "high" else 0.10
        # Account for variable serial cadence without making long gaps snap.
        alpha = 1 - (1 - alpha) ** min(2.0, max(0.25, dt_s / 0.02))
        self.position = tuple(a + alpha * (b - a) for a, b in zip(self.position, point))
        return self.position


class StartupBaseline:
    """Collect three magnet-free seconds before live estimation starts.

    The stored calibration baseline guards against accidentally learning a
    stationary magnet as zero. A larger environmental offset needs inspection.
    """
    def __init__(self, reference, signal_gate=6.0, duration_ms=3000):
        self.reference = tuple(reference)
        self.signal_gate = signal_gate
        self.duration_ms = duration_ms
        self.start_ms = None
        self.samples = []
        self.value = None
        self.last_ms = None
        self.status = "Mıknatısı uzaklaştırın · baseline bekleniyor"

    def reset(self):
        self.start_ms = None
        self.samples.clear()
        self.value = None
        self.last_ms = None
        self.status = "Mıknatısı uzaklaştırın · baseline bekleniyor"

    def update(self, frame):
        if self.value is not None:
            return self.value
        if (self.last_ms is not None and
                ((frame.ms - self.last_ms) & 0xFFFFFFFF) > 200):
            self.reset()
        self.last_ms = frame.ms
        if max(abs(a - b) for a, b in zip(frame.raw, self.reference)) >= self.signal_gate:
            self.start_ms = None
            self.samples.clear()
            self.status = "Mıknatısı uzaklaştırın · baseline bekleniyor"
            return None
        if self.start_ms is None:
            self.start_ms = frame.ms
        self.samples.append(frame.raw)
        elapsed = (frame.ms - self.start_ms) & 0xFFFFFFFF
        if elapsed < self.duration_ms:
            self.status = f"Mıknatıssız baseline: {elapsed / 1000:.1f}/3.0 sn"
            return None
        medians = tuple(statistics.median(row[i] for row in self.samples)
                        for i in range(4))
        # Do not accept a moving magnet or unstable electrical offset.
        if any(max(row[i] for row in self.samples) -
               min(row[i] for row in self.samples) > 4 for i in range(4)):
            self.start_ms = None
            self.samples.clear()
            self.status = "Baseline kararsız · mıknatısı uzaklaştırın"
            return None
        self.value = medians
        self.status = "Güncel baseline hazır"
        return self.value


class TemporalTracker:
    """Debounce detection, reject one-frame jumps, then filter accepted positions.

    A short missing run is only *assumed* transient. After 160 ms without a
    valid estimate the position is cleared; magnetic removal and a long sensor
    dropout cannot be distinguished from the available four channels alone.
    """
    def __init__(self, signal_gate: float = 6.0, filter_kind: str = "ema",
                 *, continuity: bool = False):
        if filter_kind not in ("ema", "median"):
            raise ValueError("filter_kind must be 'ema' or 'median'")
        self.signal_gate = signal_gate
        self.continuity = continuity
        self.filter = (MotionEMAFilter() if continuity and filter_kind == "ema" else
                       AdaptiveEMAFilter() if filter_kind == "ema" else MedianPositionFilter())
        self.last_ms = None
        self.position = None
        self.last_raw = None
        self.good_count = 0
        self.acquiring = None
        self.missing_since = None
        self.pending = None
        self.pending_count = 0
        self.history = deque(maxlen=5)
        self.last_adc = None
        self.last_accepted_adc = None
        self.velocity = (0.0, 0.0)

    def _clear(self):
        self.position = None
        self.last_raw = None
        self.good_count = 0
        self.acquiring = None
        self.missing_since = None
        self.pending = None
        self.pending_count = 0
        self.history.clear()
        self.last_adc = None
        self.last_accepted_adc = None
        self.velocity = (0.0, 0.0)

    def _continuous_update(self, frame, estimate, raw, dt_s, result):
        previous_adc = self.last_adc
        self.last_adc = frame.raw
        adc_step = (math.dist(frame.raw, previous_adc)
                    if previous_adc is not None else 0.0)
        history_velocity = self.velocity
        if len(self.history) >= 2:
            first_ms, first_pos = self.history[0]
            last_ms, last_pos = self.history[-1]
            history_dt = ((last_ms - first_ms) & 0xFFFFFFFF) / 1000.0
            if history_dt > 0:
                history_velocity = tuple((a - b) / history_dt
                                         for a, b in zip(last_pos, first_pos))
        trend = tuple(0.5 * a + 0.5 * b
                      for a, b in zip(self.velocity, history_velocity))
        predicted = tuple(p + max(-6.0, min(6.0, v * dt_s))
                          for p, v in zip(self.position, trend))
        innovation = tuple(r - p for r, p in zip(raw, predicted))
        distance = math.hypot(*innovation)
        ambiguous = (estimate.confidence == "low" or
                     (estimate.uncertainty_mm or 0) > 15.0)
        # Near-identical ADC signatures cannot justify a distant branch switch.
        # Keep the prior with explicit low confidence until new signal evidence arrives.
        cumulative_adc = (math.dist(frame.raw, self.last_accepted_adc)
                          if self.last_accepted_adc is not None else adc_step)
        if ambiguous and adc_step <= 4.0 and cumulative_adc <= 6.0 and distance > 8.0:
            self.velocity = tuple(v * 0.75 for v in self.velocity)
            return result("ambiguous", "low", self.position)

        speed = math.hypot(*trend)
        opposing = (speed > 25 and distance > 3 and
                    sum(a * b for a, b in zip(innovation, trend)) <
                    -0.25 * distance * speed)
        if ambiguous and opposing and adc_step < 8.0 and distance > 8.0:
            return result("ambiguous", "low", self.position)

        # A physically plausible velocity envelope prevents a persistent wrong
        # KNN branch from resetting the filter to a distant coordinate.
        step_limit = ((12.0 if estimate.confidence == "high" else 7.0) +
                      min(5.0, 0.08 * adc_step)) * min(2.0, max(0.5, dt_s / 0.02))
        target = raw
        limited = distance > step_limit
        if limited:
            target = tuple(p + a * step_limit / distance
                           for p, a in zip(predicted, innovation))
        moving = (adc_step > 4.0 or speed > 25.0 or
                  (distance >= 3.0 and cumulative_adc > 6.0))
        previous = self.position
        if isinstance(self.filter, MotionEMAFilter):
            self.position = self.filter.update(target, estimate.confidence, dt_s,
                                               adc_step=adc_step, moving=moving)
        else:
            self.position = self.filter.update(target, estimate.confidence, dt_s)
        instant_velocity = tuple((a - b) / dt_s for a, b in zip(self.position, previous))
        self.velocity = tuple(0.55 * old + 0.45 * new
                              for old, new in zip(self.velocity, instant_velocity))
        self.history.append((frame.ms, self.position))
        self.last_raw = raw
        self.last_accepted_adc = frame.raw
        return result("tracking", "low" if limited or ambiguous else "high",
                      self.position)

    def reset(self):
        self._clear()
        self.last_ms = None

    def update(self, frame: Frame, estimate: Estimate) -> TrackResult:
        ms = frame.ms
        elapsed = 20 if self.last_ms is None else (ms - self.last_ms) & 0xFFFFFFFF
        self.last_ms = ms
        if elapsed > 1000:  # disconnected, reset, or stale serial backlog
            self._clear()
            elapsed = 20
        dt_s = max(0.001, elapsed / 1000.0)
        raw = ((estimate.x_mm, estimate.y_mm) if estimate.x_mm is not None else None)
        raw_confidence = estimate.confidence

        def result(state, confidence, position=None):
            return TrackResult(ms, estimate.x_mm, estimate.y_mm,
                               None if position is None else position[0],
                               None if position is None else position[1],
                               confidence, state, estimate.signal_adc,
                               raw_confidence, estimate.status)

        if self.position is None:
            valid = raw is not None and estimate.signal_adc >= 1.5 * self.signal_gate
            if not valid:
                self.good_count = 0
                self.acquiring = None
                return result("lost", "none")
            if self.acquiring is None or math.dist(raw, self.acquiring) > 8.0:
                self.good_count = 1
            else:
                self.good_count += 1
            self.acquiring = raw
            if self.good_count < 2:
                return result("acquiring", "none")
            self.position = self.filter.reset(raw)
            self.last_raw = raw
            self.last_adc = frame.raw
            self.last_accepted_adc = frame.raw
            self.history.append((frame.ms, self.position))
            self.missing_since = None
            return result("tracking", estimate.confidence, self.position)

        valid = raw is not None and estimate.signal_adc >= 0.8 * self.signal_gate
        if not valid:
            self.pending = None
            self.pending_count = 0
            if self.missing_since is None:
                self.missing_since = ms
            if ((ms - self.missing_since) & 0xFFFFFFFF) >= 160:
                self._clear()
                return result("lost", "none")
            return result("held", "low", self.position)

        self.missing_since = None
        if self.continuity:
            return self._continuous_update(frame, estimate, raw, dt_s, result)
        max_step = max(8.0, 300.0 * dt_s)
        if math.dist(raw, self.last_raw) > max_step:
            if self.pending is not None and math.dist(raw, self.pending) <= 8.0:
                self.pending_count += 1
            else:
                self.pending_count = 1
            self.pending = raw
            if self.pending_count < 3:
                return result("outlier", "low", self.position)
            # A persistent relocation is movement, not a one-frame spike.
            self.position = self.filter.reset(raw)
            self.last_raw = raw
            self.pending = None
            self.pending_count = 0
            return result("tracking", estimate.confidence, self.position)

        self.pending = None
        self.pending_count = 0
        self.position = self.filter.update(raw, estimate.confidence, dt_s)
        self.last_raw = raw
        return result("tracking", estimate.confidence, self.position)


class CsvRecorder:
    FIELDS = ("timestamp_ms", "S1_adc", "S2_adc", "S3_adc", "S4_adc",
              "raw_x_mm", "raw_y_mm", "filtered_x_mm", "filtered_y_mm",
              "confidence", "state", "raw_confidence", "raw_status", "signal_adc")

    def __init__(self, path):
        self.file = open(path, "w", newline="", encoding="utf-8")
        self.writer = csv.DictWriter(self.file, fieldnames=self.FIELDS)
        self.writer.writeheader()

    def write(self, frame: Frame, result: TrackResult):
        self.writer.writerow(dict(zip(self.FIELDS, (
            frame.ms, *frame.raw, result.raw_x_mm, result.raw_y_mm,
            result.x_mm, result.y_mm, result.confidence, result.state,
            result.raw_confidence, result.raw_status, result.signal_adc))))
        self.file.flush()

    def close(self):
        self.file.close()
