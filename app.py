#!/usr/bin/env python3
"""MagTrack Uno — Arduino four-channel serial capture, calibration and live UI.

Usage: python app.py --help
Only third party runtime dependency for *real serial* mode is pyserial.
Simulation, unit tests, and core algorithms work with Python stdlib alone.
"""
from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path
import queue
import random
import statistics
import sys
import threading
import time

from magtrack import (
    Frame, PositionEstimator, SENSOR_XY, create_calibration, demo_calibration,
    demo_trajectory, guided_grid, load_calibration, make_grid, mean_channels,
    parse_frame, save_calibration, sensor_index_at, sensor_sample_warning,
    stdev_channels, synth_raw,
)
from temporal_tracker import CsvRecorder, StartupBaseline, TemporalTracker, TrackResult

BAUD = 115200


def open_serial(port: str, timeout: float = 0.25):
    try:
        import serial
    except ImportError as exc:
        raise RuntimeError("pyserial eksik. Önce: python -m pip install -r requirements.txt") from exc
    try:
        return serial.Serial(port, BAUD, timeout=timeout)
    except serial.SerialException as exc:
        raise RuntimeError(f"Seri port açılamadı ({port}): {exc}") from exc


def capture_frames(ser, seconds: float = 1.4, settle: float = 0.25) -> list[Frame]:
    """Capture serial frames; discard unstable interval after magnet moves."""
    start = time.monotonic()
    samples: list[Frame] = []
    while time.monotonic() - start < seconds:
        line = ser.readline()
        frame = parse_frame(line)
        if frame is not None and time.monotonic() - start >= settle:
            samples.append(frame)
    if len(samples) < 15:
        raise RuntimeError(f"Yetersiz veri: {len(samples)} örnek. Port, baud ve Arduino kodunu kontrol edin.")
    return samples


def connect_wait(port: str):
    ser = open_serial(port)
    # Uno resets on serial port opening; give the bootloader time to finish.
    time.sleep(2.2)
    ser.reset_input_buffer()
    return ser


def cmd_check(args) -> None:
    print(f"Arduino portu: {args.port}. Mıknatısı 20-30 cm uzağa koyun.")
    input("Hazır olduğunda Enter: ")
    with connect_wait(args.port) as ser:
        baseline_frames = capture_frames(ser, seconds=1.8)
        baseline = mean_channels(baseline_frames)
        stdev = stdev_channels(baseline_frames)
        print("\nMıknatıs yokken 4 kanal (ADC 0..1023):")
        for i, (m, s) in enumerate(zip(baseline, stdev), 1):
            status = "UYARI: 0/1023'e yakın" if m < 15 or m > 1008 else "OK"
            print(f"  S{i} (A{i-1}): {m:6.1f} ± {s:4.1f} ADC  [{status}]")
        if any(m < 15 or m > 1008 for m in baseline):
            print("Kablo, sensör pin sırası ve sensör beslemesini kontrol edin.")
        print("\nŞimdi mıknatısı tek tek S1, S2, S3, S4 yakınına getirirken polariteyi sabit tutun.")
        for i in range(4):
            input(f"Mıknatıs S{i+1} yakınındayken Enter: ")
            ser.reset_input_buffer()
            frames = capture_frames(ser)
            means = mean_channels(frames)
            delta = [m - b for m, b in zip(means, baseline)]
            print("  ΔADC:", "  ".join(f"S{j+1}={d:+.1f}" for j, d in enumerate(delta)))
            if abs(delta[i]) < 6:
                print(f"  UYARI: S{i+1} için sinyal küçük. Önce yerleşim ve bağlantıyı kontrol edin.")
    print("\nKontrol tamam. Sensör işaretleri/mesafeleri sabitse kalibrasyona geçin.")


def location_hint(x: float, y: float) -> str:
    """Unambiguous top-view guidance; no guesses based on cable directions."""
    nearest = sensor_index_at(x, y)
    if nearest is not None:
        names = ("UST-SOL", "UST-SAG", "ALT-SOL", "ALT-SAG")
        return f"[S{nearest+1} MERKEZI / {names[nearest]}]"
    if abs(x) < 0.001 and abs(y) < 0.001:
        return "[TAM MERKEZ]"
    vertical = "UST" if y > 0 else "ALT" if y < 0 else "ORTA"
    horizontal = "SOL" if x < 0 else "SAG" if x > 0 else "ORTA"
    return f"[{vertical}-{horizontal}]"


def cmd_calibrate(args) -> None:
    # Intentionally use familiar reading order (top-left to bottom-right).
    # Old v1 wizard used bottom-left first and caused physical Y inversions.
    positions = guided_grid(args.grid, args.half_span_mm)
    print("\nYENI KALIBRASYON: X saga, Y yukari; S1 UST-SOL, S2 UST-SAG,")
    print("S3 ALT-SOL, S4 ALT-SAG. Bacaklarin baktigi yon onemli DEGIL.")
    print("Sadece sensörün fiziki merkezine gore miknatisin MERKEZINI isaretleyin.")
    print("Onemli: Ilk satir USTTE ve soldan saga; sonra asagi inilir.")
    print(f"Ölçüm alanı X/Y ±{args.half_span_mm:g} mm; "
          f"{args.grid}x{args.grid} = {len(positions)} nokta.")
    print("SENSOR KONUMU: S1=(-20,+20); S2=(+20,+20); "
          "S3=(-20,-20); S4=(+20,-20) mm.")
    print("Yalnizca miknatisin SABIT YUKSEKLIKTE ve AYNI kutbu asagida olacak.")
    print("Her noktada beklenen sensör kanalini otomatik kontrol edecegiz.")
    print("Yapilan yanlis nokta olcumunu 'r' ile yeniden alabilirsiniz.")
    print("Mıknatısı en az 20-30 cm uzaklaştırın.")
    input("Hazır olduğunda Enter: ")
    with connect_wait(args.port) as ser:
        baseline_frames = capture_frames(ser, seconds=args.sample_seconds)
        baseline = mean_channels(baseline_frames)
        noise = stdev_channels(baseline_frames)
        print("Ofsetler:", ", ".join(f"S{i+1}={v:.1f}" for i, v in enumerate(baseline)))
        if any(v < 15 or v > 1008 for v in baseline):
            raise RuntimeError("Bazı kanallar uç değerde. Kabloları düzeltmeden devam etmeyin.")
        samples = []
        for index, (x, y) in enumerate(positions, 1):
            while True:
                hint = location_hint(x, y)
                input(f"[{index:02}/{len(positions)}] X={x:+.1f}, Y={y:+.1f} mm "
                      f"{hint} -> Yerleştirip Enter: ")
                ser.reset_input_buffer()
                data = capture_frames(ser, seconds=args.sample_seconds)
                mean = mean_channels(data)
                delta = [a - b for a, b in zip(mean, baseline)]
                signal = max(map(abs, delta))
                if any(v < 5 or v > 1018 for v in mean):
                    print("  UYARI: ADC uç değerde; mesafeyi/bağlantıları kontrol edin.")
                warning = sensor_sample_warning(x, y, delta)
                if warning:
                    print("  HATALI KONUM / KANAL ESLESMESI:", warning)
                    retry = input("  Tekrar için 'r', iptal için Enter: ").strip().lower()
                    if retry == 'r':
                        continue
                    raise RuntimeError("Kalibrasyon yanlış eşleşmeyle kaydedilmedi.")
                if signal < max(6.0, 5.0 * max(noise)):
                    print(f"  UYARI: Zayıf sinyal {signal:.1f} ADC. "
                          "Bu noktanın doğruluğu düşük olabilir.")
                else:
                    dominant = max(range(4), key=lambda i: abs(delta[i])) + 1
                    print(f"  Ölçüldü: sinyal {signal:.1f} ADC; "
                          f"en güçlü kanal S{dominant}.")
                choice = input("  Kabul: Enter | Yeniden ölç: r | İptal: q: ").strip().lower()
                if choice == "r":
                    continue
                if choice == "q":
                    raise RuntimeError("Kalibrasyon iptal edildi; yeni dosya kaydedilmedi.")
                samples.append(mean)
                break
    calibration = create_calibration(baseline, noise, positions, samples,
                                     args.half_span_mm, args.height_mm)
    save_calibration(args.output, calibration)
    print(f"\nKalibrasyon kaydedildi: {Path(args.output).resolve()}")
    print("Sıradaki adım: app.py audit; sonra app.py live. "
          "Kalibrasyon alanının dışı garanti değildir.")


def cmd_audit(args) -> None:
    """Independent physical corner test after calibration; does not alter calibration."""
    cal = load_calibration(args.calibration)
    estimator = PositionEstimator(cal)
    print("\nFIZIKSEL SENSOR DOGRULAMASI")
    print("Miknatisin merkezini S1,S2,S3,S4 UZERINE koyun, "
          "kalibrasyondaki yuksekligi ve kutbu koruyun.")
    print("S1=ust-sol; S2=ust-sag; S3=alt-sol; S4=alt-sag (USTTEN GORUNUS).")
    with connect_wait(args.port) as ser:
        successes = 0
        for i, (x, y) in enumerate(SENSOR_XY):
            input(f"S{i+1} noktasina X={x:+g},Y={y:+g} yerleştirip Enter: ")
            ser.reset_input_buffer()
            frames = capture_frames(ser, seconds=args.sample_seconds)
            raw = mean_channels(frames)
            d = [v-b for v,b in zip(raw, cal['baseline'])]
            dominant = max(range(4), key=lambda j: abs(d[j]))
            result = estimator.estimate(raw)
            error = (math.dist((x, y), (result.x_mm, result.y_mm))
                     if result.x_mm is not None else None)
            print(f"  En güçlü kanal: S{dominant+1}; "
                  f"beklenen: S{i+1}; "
                  f"X/Y tahmin: ({result.x_mm:+.1f},{result.y_mm:+.1f}) mm"
                  if result.x_mm is not None else
                  f"  En güçlü kanal S{dominant+1}; KONUM YOK ({result.status})")
            if error is not None:
                print(f"  Referans noktaya uzaklık: {error:.1f} mm")
            if dominant == i and error is not None and error <= args.max_error_mm:
                successes += 1
            else:
                print("  KONTROL BASARISIZ: kalibrasyonda yön/konum "
                      "karışmış olabilir; yeniden kalibre edin.")
    print(f"\nDört fiziksel sensör kontrolü: {successes}/4 PASS")
    if successes < 4:
        raise RuntimeError("Köşe doğrulaması tamamlanamadı. Konum takibini doğru saymayın.")


class ReaderThread(threading.Thread):
    """Read serial in a background thread so Tk UI never waits for USB."""
    def __init__(self, port: str, output: queue.Queue, stop: threading.Event):
        super().__init__(daemon=True)
        self.port = port
        self.output = output
        self.stop = stop

    def run(self):
        try:
            with open_serial(self.port) as ser:
                while not self.stop.is_set():
                    line = ser.readline()
                    frame = parse_frame(line)
                    if frame is not None:
                        if self.output.full():
                            try:
                                self.output.get_nowait()
                            except queue.Empty:
                                pass
                        self.output.put_nowait(frame)
        except Exception as exc:
            try:
                self.output.put_nowait(("ERROR", str(exc)))
            except queue.Full:
                pass


class TrackerUI:
    """Simple Tkinter visualization; screen position is NOT proof of real accuracy."""
    def __init__(self, *, demo: bool, port: str | None = None,
                 calibration: dict | None = None, log_csv: str | None = None,
                 filter_kind: str = "ema", show_raw: bool = False):
        try:
            import tkinter as tk
        except ImportError as exc:
            raise RuntimeError("Tkinter bulunamadı. Ubuntu: sudo apt install python3-tk") from exc

        self.tk = tk
        self.root = tk.Tk()
        self.root.title("MagTrack Uno — 2D Manyetik Konum Takibi" + (" [SİMÜLASYON]" if demo else ""))
        self.root.configure(bg="#101b29")
        self.root.resizable(False, False)
        self.demo = demo
        self.port = port
        self.calibration = calibration
        self.estimator = PositionEstimator(calibration) if calibration else None
        self.filter_kind = filter_kind
        self.baseline = (StartupBaseline(self.estimator.baseline, self.estimator.signal_gate)
                         if self.estimator and not demo else None)
        self.tracker = (TemporalTracker(self.estimator.signal_gate, filter_kind,
                                        continuity=not demo)
                        if self.estimator else None)
        self.show_raw = tk.BooleanVar(value=show_raw)
        self.recorder = CsvRecorder(log_csv) if log_csv else None
        self.last_frame_wall = None
        self.silent = False
        self.reader_error = False
        self.stop = threading.Event()
        self.queue: queue.Queue = queue.Queue(maxsize=300)
        self.reader = None
        self.sim_time = time.monotonic()
        self.sim_rng = random.Random(2026)
        self.origin_x = 220
        self.origin_y = 220
        self.cal_span = (float(calibration['geometry']['half_span_mm'])
                         if calibration else None)
        self.viewport_half_mm = max(50.0, (self.cal_span or 0.0) * 1.3)
        self.scale = 175.0 / self.viewport_half_mm  # viewport adjusts to calibrated area
        self.prev = []
        self.draw_static()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        if not demo:
            self.reader = ReaderThread(port, self.queue, self.stop)
            self.reader.start()
        self.root.after(60, self.update)

    def draw_static(self):
        tk = self.tk
        mode = "SİMÜLASYON / SAHTE ÖLÇÜMLER" if self.demo else f"ARDUINO / {self.port}"
        tk.Label(self.root, text="MAGTRACK UNO", bg="#101b29", fg="#f2f5fa",
                 font=("Arial", 16, "bold")).pack(pady=(12, 0))
        tk.Label(self.root, text=mode, bg="#101b29", fg="#d6a955",
                 font=("Arial", 10)).pack()
        self.canvas = tk.Canvas(self.root, width=440, height=440, bg="#172536",
                                highlightthickness=0)
        self.canvas.pack(padx=18, pady=(12, 10))
        outer = self.viewport_half_mm
        self.canvas.create_rectangle(*self.to_xy(-outer, outer),
                                     *self.to_xy(outer, -outer),
                                     outline="#64758b", width=2)
        for i in range(-2, 3):
            m = outer * i / 2.5
            self.canvas.create_line(*self.to_xy(m, -outer), *self.to_xy(m, outer),
                                    fill="#314358", dash=(2, 5))
            self.canvas.create_line(*self.to_xy(-outer, m), *self.to_xy(outer, m),
                                    fill="#314358", dash=(2, 5))
        # 100 mm physical plate, cell boundaries every 20 mm.
        self.canvas.create_rectangle(*self.to_xy(-50, 50), *self.to_xy(50, -50),
                                     outline="#a9b9cb", width=2)
        for m in (-30, -10, 10, 30):
            self.canvas.create_line(*self.to_xy(m, -50), *self.to_xy(m, 50), fill="#64758b")
            self.canvas.create_line(*self.to_xy(-50, m), *self.to_xy(50, m), fill="#64758b")
        self.canvas.create_line(*self.to_xy(-outer, 0), *self.to_xy(outer, 0),
                                fill="#7191a8")
        self.canvas.create_line(*self.to_xy(0, -outer), *self.to_xy(0, outer),
                                fill="#7191a8")
        # Physical sensor square (turquoise) != calibrated tracking area (gold).
        self.canvas.create_rectangle(*self.to_xy(-20, 20), *self.to_xy(20, -20),
                                     outline="#279e91", dash=(3, 4), width=1)
        if self.cal_span is not None:
            c = self.cal_span
            self.canvas.create_rectangle(*self.to_xy(-c, c), *self.to_xy(c, -c),
                                         outline="#c8a45c", dash=(7, 4), width=2)
            lx, ly = self.to_xy(-c, c)
            self.canvas.create_text(lx + 3, ly - 10, anchor="w",
                                    text=f"Kalibrasyon: ±{c:g} mm",
                                    fill="#d5b678", font=("Arial", 9))
        for idx, (sx, sy) in enumerate(SENSOR_XY):
            px, py = self.to_xy(sx, sy)
            self.canvas.create_rectangle(px - 8, py - 8, px + 8, py + 8,
                                         fill="#279e91", outline="")
            self.canvas.create_text(px, py - 18, text=f"S{idx+1}",
                                    fill="#b9eae4", font=("Arial", 10, "bold"))
        self.canvas.create_text(210, 431, text="X sağa (+)  ·  Y yukarı (+)  ·  Birim: mm",
                                fill="#96afc2", font=("Arial", 10))
        self.marker = self.canvas.create_oval(0, 0, 0, 0, fill="#e9bb64", outline="white", width=2,
                                               state="hidden")
        self.raw_marker = self.canvas.create_oval(0, 0, 0, 0, fill="", outline="#7db4ea",
                                                   width=2, state="hidden")
        tk.Checkbutton(self.root, text="Ham konumu göster (mavi halka)",
                       variable=self.show_raw, bg="#101b29", fg="#b9d7ed",
                       selectcolor="#172536", activebackground="#101b29").pack()
        self.status = tk.Label(self.root, text="Seri veri bekleniyor...", bg="#101b29",
                               fg="#d4e0ee", font=("Arial", 11), wraplength=450)
        self.status.pack()
        self.values = tk.Label(self.root, text="S1: --   S2: --   S3: --   S4: --",
                               bg="#101b29", fg="#9acfc8", font=("Consolas", 11))
        self.values.pack(pady=(6, 0))
        self.position = tk.Label(self.root, text="X: -- mm   Y: -- mm",
                                 bg="#101b29", fg="#f2f5fa", font=("Consolas", 13, "bold"))
        self.position.pack(pady=(5, 8))
        self.raw_position = tk.Label(self.root, text="", bg="#101b29",
                                     fg="#7db4ea", font=("Consolas", 10))
        self.raw_position.pack()
        self.root.geometry("480x670")

    def to_xy(self, x_mm: float, y_mm: float):
        return self.origin_x + x_mm * self.scale, self.origin_y - y_mm * self.scale

    def process_frame(self, frame: Frame):
        if self.estimator is None:
            return None
        if self.baseline and self.baseline.value is None:
            value = self.baseline.update(frame)
            if value is None:
                result = TrackResult(frame.ms, None, None, None, None, "none", "baseline",
                                     0.0, "none", self.baseline.status)
                if self.recorder:
                    self.recorder.write(frame, result)
                self.last_frame_wall = time.monotonic()
                self.silent = False
                self.reader_error = False
                return result
            live_cal = dict(self.calibration, baseline=list(value))
            self.estimator = PositionEstimator(live_cal)
            self.tracker = TemporalTracker(self.estimator.signal_gate, self.filter_kind,
                                            continuity=True)
        estimate = self.estimator.estimate(frame.raw)
        result = self.tracker.update(frame, estimate)
        if self.recorder:
            self.recorder.write(frame, result)
        self.last_frame_wall = time.monotonic()
        self.silent = False
        self.reader_error = False
        return result

    def render_frame(self, frame: Frame, track=None):
        self.values.configure(text="  ".join(f"S{i+1}: {v:04d}" for i, v in enumerate(frame.raw)))
        if track is None:
            self.status.configure(text="Ham ADC ölçümü: konum için kalibrasyon gerekli")
            return
        if self.show_raw.get() and track.raw_x_mm is not None:
            rx, ry = self.to_xy(track.raw_x_mm, track.raw_y_mm)
            self.canvas.coords(self.raw_marker, rx - 10, ry - 10, rx + 10, ry + 10)
            self.canvas.itemconfigure(self.raw_marker, state="normal")
            self.raw_position.configure(text=f"Ham X: {track.raw_x_mm:+6.1f}  Y: {track.raw_y_mm:+6.1f} mm")
        else:
            self.canvas.itemconfigure(self.raw_marker, state="hidden")
            self.raw_position.configure(text="")
        if track.state == "baseline":
            self.status.configure(text=track.raw_status)
            self.position.configure(text="X: -- mm   Y: -- mm")
            self.canvas.itemconfigure(self.marker, state="hidden")
            return
        labels = {"high": "Yüksek", "low": "Düşük", "none": "Yok"}
        states = {"tracking": "Takip", "held": "Geçici kayıp",
                  "outlier": "Aykırı ölçüm", "ambiguous": "Belirsiz imza",
                  "acquiring": "Algılama", "lost": "Konum yok"}
        detail = (f" · {track.raw_status}" if track.confidence == "low"
                  and track.state == "tracking" else "")
        self.status.configure(text=f"{states[track.state]} · Güven: "
                                   f"{labels[track.confidence]} · "
                                   f"{track.signal_adc:.1f} ADC{detail}")
        if track.x_mm is None:
            self.position.configure(text="X: -- mm   Y: -- mm")
            self.canvas.itemconfigure(self.marker, state="hidden")
            self.canvas.delete("trail")
            self.prev.clear()
            return
        self.position.configure(text=f"X: {track.x_mm:+6.1f} mm    Y: {track.y_mm:+6.1f} mm")
        px, py = self.to_xy(track.x_mm, track.y_mm)
        self.canvas.coords(self.marker, px - 7, py - 7, px + 7, py + 7)
        self.canvas.itemconfigure(self.marker, state="normal",
                                  fill="#e9bb64" if track.confidence == "high" else "#a9a9a9")
        if self.prev and math.dist(self.prev[-1], (px, py)) < 55:
            self.canvas.create_line(*self.prev[-1], px, py, fill="#ae8a4a", width=2,
                                    tags="trail")
        self.prev.append((px, py))
        if len(self.prev) > 160:
            self.canvas.delete("trail")
            self.prev = self.prev[-1:]

    def update(self):
        if self.stop.is_set():
            return
        if self.demo:
            t = time.monotonic() - self.sim_time
            x = 12.0 * math.sin(2 * math.pi * t / 6.0)
            y = 10.0 * math.sin(4 * math.pi * t / 6.0)
            raw = synth_raw(x, y, self.sim_rng)
            frame = Frame(int(t * 1000), raw)
            self.render_frame(frame, self.process_frame(frame))
        else:
            last_frame = None
            last_track = None
            for _ in range(100):
                try:
                    message = self.queue.get_nowait()
                except queue.Empty:
                    break
                if isinstance(message, tuple) and message[0] == "ERROR":
                    self.reader_error = True
                    if self.tracker:
                        self.tracker.reset()
                    if self.baseline:
                        self.baseline.reset()
                    self.position.configure(text="X: -- mm   Y: -- mm")
                    self.canvas.itemconfigure(self.marker, state="hidden")
                    self.canvas.itemconfigure(self.raw_marker, state="hidden")
                    self.canvas.delete("trail")
                    self.prev.clear()
                    self.status.configure(text=f"HATA: {message[1]}")
                else:
                    last_frame = message
                    last_track = self.process_frame(message)
            if last_frame is not None:
                self.render_frame(last_frame, last_track)
            elif (self.tracker and self.last_frame_wall is not None
                  and not self.reader_error
                  and not self.silent and time.monotonic() - self.last_frame_wall > 0.5):
                self.tracker.reset()
                if self.baseline:
                    self.baseline.reset()
                self.silent = True
                self.position.configure(text="X: -- mm   Y: -- mm")
                self.status.configure(text="Seri veri kesildi · Güven: Yok")
                self.canvas.itemconfigure(self.marker, state="hidden")
                self.canvas.itemconfigure(self.raw_marker, state="hidden")
                self.canvas.delete("trail")
                self.prev.clear()
        self.root.after(50, self.update)

    def close(self):
        self.stop.set()
        if self.recorder:
            self.recorder.close()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def cmd_demo(args) -> None:
    cal = demo_calibration(grid=5)
    if not args.headless:
        TrackerUI(demo=True, calibration=cal).run()
        return
    estimator = PositionEstimator(cal)
    rng = random.Random(20261122)
    errors = []
    found = 0
    missing = []
    for x, y in demo_trajectory(500):
        raw = synth_raw(x, y, rng)
        e = estimator.estimate(raw)
        if e.x_mm is None:
            missing.append((x, y))
            continue
        found += 1
        errors.append(math.hypot(e.x_mm - x, e.y_mm - y))
    if not errors:
        raise RuntimeError("Simülasyonda hiçbir konum bulunamadı")
    print("SİMÜLASYON TESTİ (GERÇEK DONANIM TESTİ DEĞİLDİR)")
    print(f"Örnek sayısı: {found}/500")
    print(f"Ortalama hata: {statistics.fmean(errors):.2f} mm")
    print(f"RMS hata: {(statistics.fmean(v*v for v in errors))**0.5:.2f} mm")
    print(f"Maksimum hata: {max(errors):.2f} mm")
    print(f"Algılanamayan: {len(missing)}")
    if len(errors) < 475 or statistics.fmean(errors) > 8.0:
        raise SystemExit("SİMÜLASYON KABUL TESTİ: FAIL")
    print("SİMÜLASYON KABUL TESTİ: PASS")



def cmd_validate(args) -> None:
    """Log off-grid measurements separately from training/calibration data."""
    cal = load_calibration(args.calibration)
    estimator = PositionEstimator(cal)
    records = []
    print("Doğrulama: kalibrasyonda KULLANILMAMIŞ gerçek X/Y noktalarını ölçün.")
    print("X sağa / Y yukarı, birim mm; mıknatısın kutbu ve yüksekliği sabit kalmalı.")
    print("Koordinat biçimi: 5,-7.5; çıkmak için q.")
    with connect_wait(args.port) as ser:
        while True:
            entry = input("Gerçek X,Y (mm) veya q: ").strip()
            if entry.lower() in ("q", "quit", "çık", "cik"):
                break
            try:
                x_text, y_text = entry.replace(";", ",").split(",")
                x, y = float(x_text.strip()), float(y_text.strip())
            except ValueError:
                print("Hatalı biçim. Örnek: 5,-7.5")
                continue
            if not all(map(math.isfinite, (x, y))):
                print("Koordinatlar sonlu sayılar olmalı")
                continue
            input(f"Mıknatısı ({x:g}, {y:g}) mm noktasında sabitleyip Enter: ")
            ser.reset_input_buffer()
            frames = capture_frames(ser, seconds=args.sample_seconds)
            raw = mean_channels(frames)
            estimate = estimator.estimate(raw)
            error = None
            if estimate.x_mm is not None:
                error = math.hypot(estimate.x_mm - x, estimate.y_mm - y)
                print(f"  Tahmin=({estimate.x_mm:+.2f},{estimate.y_mm:+.2f}) mm; hata={error:.2f} mm | {estimate.status}")
            else:
                print(f"  Konum bulunamadı: {estimate.status}")
            records.append({"actual_x_mm": x, "actual_y_mm": y,
                            "estimate_x_mm": estimate.x_mm, "estimate_y_mm": estimate.y_mm,
                            "error_mm": error, "status": estimate.status,
                            **{f"S{i+1}_adc": round(v, 2) for i, v in enumerate(raw)}})
    if not records:
        print("Doğrulama noktası girilmedi; dosya oluşturulmadı.")
        return
    with open(args.output, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    errors = [r["error_mm"] for r in records if r["error_mm"] is not None]
    print(f"CSV kaydedildi: {Path(args.output).resolve()}")
    print(f"Başarılı tahmin: {len(errors)}/{len(records)}")
    if errors:
        print(f"Ortalama hata: {statistics.fmean(errors):.2f} mm")
        print(f"RMS hata: {statistics.fmean(e*e for e in errors)**0.5:.2f} mm")
        print(f"Maksimum hata: {max(errors):.2f} mm")


def cmd_live(args) -> None:
    cal = load_calibration(args.calibration) if args.calibration else None
    if args.log_csv and cal is None:
        raise ValueError("CSV konum kaydı için kalibrasyon gerekli")
    if cal is None:
        print("Uyarı: kalibrasyon verilmedi. Ekranda yalnızca ham sensör değerleri gösterilecek.")
    TrackerUI(demo=False, port=args.port, calibration=cal,
              log_csv=args.log_csv, filter_kind=args.filter,
              show_raw=args.show_raw).run()


def make_parser():
    parser = argparse.ArgumentParser(description="Arduino Uno 4x SS49E manyetik takip")
    subs = parser.add_subparsers(dest="cmd", required=True)
    demo = subs.add_parser("demo", help="Sahte sensörlerle GUI veya başsız yazılım testi")
    demo.add_argument("--headless", action="store_true", help="Ekran olmadan sentetik hata raporu")
    demo.set_defaults(func=cmd_demo)
    check = subs.add_parser("check", help="Gerçek sensörlerden ADC bağlantı testi")
    check.add_argument("--port", required=True, help="COM3 veya /dev/ttyACM0")
    check.set_defaults(func=cmd_check)
    cal = subs.add_parser("calibrate", help="5x5 manyetik kalibrasyon (100 mm plaka)")
    cal.add_argument("--port", required=True)
    cal.add_argument("--grid", type=int, default=5)
    cal.add_argument("--half-span-mm", type=float, default=40.0)
    cal.add_argument("--height-mm", type=float, default=None,
                     help="Mıknatıs ile sensör arası gerçek yükseklik (biliniyorsa)")
    cal.add_argument("--sample-seconds", type=float, default=1.6)
    cal.add_argument("--output", default="calibration.json")
    cal.set_defaults(func=cmd_calibrate)
    audit = subs.add_parser("audit", help="Fiziksel S1..S4 yön ve koordinat doğrulaması")
    audit.add_argument("--port", required=True)
    audit.add_argument("--calibration", default="calibration_v2.json")
    audit.add_argument("--sample-seconds", type=float, default=1.6)
    audit.add_argument("--max-error-mm", type=float, default=12.0)
    audit.set_defaults(func=cmd_audit)
    validate = subs.add_parser("validate", help="Kalibrasyon dışı noktalarda gerçek hata ölçümü ve CSV")
    validate.add_argument("--port", required=True)
    validate.add_argument("--calibration", default="calibration.json")
    validate.add_argument("--output", default="validation.csv")
    validate.add_argument("--sample-seconds", type=float, default=1.6)
    validate.set_defaults(func=cmd_validate)
    live = subs.add_parser("live", help="Gerçek Arduino verisiyle GUI")
    live.add_argument("--port", required=True)
    live.add_argument("--calibration", default=None, help="Örn. calibration.json")
    live.add_argument("--filter", choices=("ema", "median"), default="ema")
    live.add_argument("--log-csv", default=None, help="Her seri karenin ADC ve konum kaydı")
    live.add_argument("--show-raw", action="store_true", help="Ham konumu mavi halka olarak göster")
    live.set_defaults(func=cmd_live)
    return parser


def main() -> int:
    args = make_parser().parse_args()
    try:
        args.func(args)
        return 0
    except (RuntimeError, ValueError, OSError, KeyboardInterrupt) as exc:
        print(f"HATA: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
