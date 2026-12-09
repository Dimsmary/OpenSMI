#!/usr/bin/env python3
"""OpenSMI Scope - host GUI for the ESP32-S3 SMI displacement meter.

Run: python smi_gui_project.py

UI: fixed-height status readouts and a global Courier New monospace font.

FFT uses count displacement in nm with its own block-average decimator.
The host display-smoothing window never changes the FFT input.
FFT low/high controls are synchronized with the new firmware; they define
both the visible frequency range and the dominant-peak search band.
MCU: 1024 samples at ADC fs / FFT dec. Host: same target rate from received
samples, limited by stream rate; selectable FFT length and independent window.
Changing the range does not improve df = fs / N.
Frame type 8 carries ADC fs + FFT dec; type 7 remains supported for old firmware.

Host-only displacement smoothing:
- Set Window (ms); 0 disables. Default: 2 ms, trailing time-window mean.
- Orange: original counted displacement. Cyan: smoothed estimate.
- Trailing mode has approximately W/2 signal delay; centered mode needs W/2
  future data and leaves that part of the live trace blank.
- Full windows only; no extrapolation across detected gaps/index resets.
- CSV keeps the seven original columns and appends smoothed displacement,
  window length and centered-mode flag, using the CURRENT display settings.
- Smoothing does not add measured sub-fringe information or change MCU counts.
Dependencies: numpy, pyserial, pyqtgraph, PySide6 (or an existing Qt binding).

"""
import sys
import csv
import time
import struct
import binascii
import itertools
import threading
import collections

import numpy as np
import serial
import serial.tools.list_ports
import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

SYNC = b'\xA5\x5A'
FT_DATA, FT_EVENT, FT_FFT, FT_PARAMS, FT_STATUS, FT_TEXT = range(1, 7)
FT_DISP_FFT = 7
FT_DECIM_FFT = 8
FT_INFO = 9
PROJECT_NAME = "OpenSMI"
GUI_VERSION = "BETA1.0.0"
PROJECT_URL = "https://dimsmary.tech"
DECIM_FFT_HDR = struct.Struct('<IIHfff')  # ADC fs, FFT dec, nbins, peak, low, high
DATA_HDR = struct.Struct('<IIIHH')          # seq, first_index, fs, dec, n
SMP_DT = np.dtype([('raw', '<i2'), ('filt', '<i2'), ('score', '<i2'), ('count', '<i4')])
EVT = struct.Struct('<IbBfi')               # index, sign, mixed, jump_mV, count
PAR = struct.Struct('<IHHfHbBfHH')
PAR_KEYS = ('fs', 'median', 'window', 'thr', 'gap', 'pol', 'stream', 'wl', 'dec', 'span')
STAT = struct.Struct('<iIIIIf')             # count, events, mixed, adc_ovf, drop, disp_nm
FFT_HDR = struct.Struct('<IHfff')           # fs, nbins, peak_hz, fmin, fmax; amplitudes nm
HISTORY = 2_000_000                         # samples kept in RAM (~72 MB)
MASK32 = 0xFFFFFFFF

PARAM_UI = [  # key, label, kind, lo, hi, step, decimals
    ('fs', 'Sample rate (Hz)', 'int', 1000, 80000, 1000, 0),
    ('median', 'Median size (odd)', 'int', 1, 63, 2, 0),
    ('window', 'Level window (samples)', 'int', 10, 64, 1, 0),
    ('hp', 'Score high-pass (Hz, 0=OFF)', 'float', 0, 2000, 1, 1),
    ('thr', 'Threshold (mV)', 'float', 0.5, 3000, 0.5, 1),
    ('fft_dec', 'FFT decimation (MCU / host)', 'int', 1, 1000, 1, 0),
    ('fft_min', 'FFT low (Hz)', 'float', 0, 39999, 1, 1),
    ('fft_max', 'FFT high (Hz)', 'float', 1, 40000, 10, 1),
    ('gap', 'Merge gap (samples)', 'int', 0, 5000, 1, 0),
    ('wl', 'Wavelength (nm)', 'float', 200, 2000, 1, 1),
    ('dec', 'Stream decimation', 'int', 1, 1000, 1, 0),
    ('span', 'OLED span (ms)', 'int', 10, 60000, 10, 0),
]


def smooth_displacement(t, displacement, window_ms, centered=False, index=None):
    """Time-weighted boxcar mean of the held count displacement, in nm.

    Integrate the original staircase exactly (zero-order hold), then take
    differences of that integral over W seconds. No spline overshoot and no
    assumed new observations. A step becomes a linear ramp of duration W.
    Unknown edges/gaps return NaN; timestamps remain aligned with input.
    """
    t = np.asarray(t, dtype=np.float64)
    x = np.asarray(displacement, dtype=np.float64)
    if t.ndim != 1 or x.shape != t.shape:
        raise ValueError('Expected equal-length one-dimensional arrays')
    if not np.isfinite(window_ms) or window_ms < 0:
        raise ValueError('Window must be finite and nonnegative')
    if window_ms == 0:
        return x.copy()
    out = np.full(t.shape, np.nan, dtype=np.float64)
    if len(t) < 2:
        return out
    w = float(window_ms) * 0.001
    valid = np.isfinite(t) & np.isfinite(x)
    dt = np.diff(t)
    cut = ~(valid[:-1] & valid[1:]) | (dt <= 0)
    # Detect abrupt cadence changes conservatively. A missing packet or
    # changing acquisition rate must not become an invented smooth ramp.
    if len(dt) > 1:
        ok = (dt[1:] > 0) & (dt[:-1] > 0)
        changed = ok & ((dt[1:] > 1.5 * dt[:-1]) | (dt[:-1] > 1.5 * dt[1:]))
        cut[1:] |= changed
        cut[:-1] |= changed
    if index is not None:
        idx = np.asarray(index, dtype=np.int64)
        if idx.shape != t.shape:
            raise ValueError('Index length differs from time length')
        di = np.diff(idx)
        cut |= di <= 0  # includes restart and uint32 wrap (conservative split)
        if len(di) > 1:
            changed = ((di[1:] > 1.5 * di[:-1]) | (di[:-1] > 1.5 * di[1:]))
            cut[1:] |= changed
            cut[:-1] |= changed
    edges = np.r_[0, np.flatnonzero(cut) + 1, len(t)]
    for a, b in zip(edges[:-1], edges[1:]):
        if b - a < 2 or not np.all(valid[a:b]):
            continue
        ts = t[a:b] - t[a]
        # Remove the large absolute displacement before integration to limit
        # cancellation when counting far from zero.
        xs = x[a:b] - x[a]
        area = np.r_[0.0, np.cumsum(xs[:-1] * np.diff(ts))]
        left = ts - (w / 2 if centered else w)
        right = ts + (w / 2 if centered else 0)
        tol = 16 * np.finfo(float).eps * max(1.0, abs(t[a]), abs(t[b-1]))
        full = (left >= -tol) & (right <= ts[-1] + tol)
        if not np.any(full):
            continue
        lo = np.clip(left[full], 0, ts[-1])
        hi = np.clip(right[full], 0, ts[-1])
        # Integral is piecewise linear because displacement is held constant.
        out[a + np.flatnonzero(full)] = x[a] + (np.interp(hi, ts, area) - np.interp(lo, ts, area)) / w
    return out


def peak_in_band(f, mag, lo, hi):
    """Dominant non-DC bin plus bounded log-parabolic peak interpolation."""
    f, mag = np.asarray(f), np.asarray(mag)
    k = np.flatnonzero((f > 0) & (f >= lo) & (f <= hi) & np.isfinite(mag) & (mag > 1e-9))
    if np.count_nonzero((f > 0) & (f >= lo) & (f <= hi)) < 3 or not len(k) or hi <= lo:
        return float('nan')
    j = k[np.argmax(mag[k])]
    if j <= 1:  # too little observation time to resolve the first AC bin
        return float('nan')
    delta = 0.0
    if 1 < j < len(mag) - 1:
        a, b, c = np.log(mag[j-1:j+2] + 1e-9)
        den = a - 2 * b + c
        if abs(den) > 1e-12:
            delta = float(np.clip(0.5 * (a-c) / den, -0.5, 0.5))
    return float(np.clip(f[j] + delta * (f[1] - f[0]), lo, hi))


def fft_block_average(displacement, ratio):
    """Average input sample cells before downsampling; never upsample.

    Integer ratios are exact block means. Fractional ratios use integrals of
    the held input; this supports FFT dec values not divisible by stream dec.
    Align to the latest sample and discard incomplete oldest blocks.
    This is a boxcar low-pass with limited stop-band rejection.
    """
    x = np.asarray(displacement, dtype=np.float64)
    if not np.isfinite(ratio) or ratio < 1:
        raise ValueError('FFT ratio must be finite and >= 1')
    if len(x) == 0 or ratio == 1:
        return x.copy()
    n = int(np.floor(len(x) / ratio))
    if n < 1:
        return np.empty(0, dtype=np.float64)
    # Remove the large DC offset before integration to preserve small changes.
    origin = x[0]
    rel = x - origin
    if ratio == int(ratio):
        d = int(ratio)
        return rel[-n*d:].reshape(n, d).mean(axis=1) + origin
    edges = len(x) - np.arange(n, -1, -1, dtype=np.float64) * ratio
    integral = np.r_[0.0, np.cumsum(rel)]
    # np.interp of the integral exactly integrates zero-order held samples.
    area = np.interp(edges, np.arange(len(x) + 1), integral)
    return np.diff(area) / ratio + origin


def displacement_spectrum(displacement, fs_eff, max_samples):
    """Mean removal + Hann + single-sided amplitude in nm; Nyquist omitted.

    Caller supplies only the latest contiguous stream segment. Smoothing is
    deliberately excluded so the displayed window cannot attenuate the FFT.
    """
    if len(displacement) < 64 or fs_eff <= 0:
        return None
    n = 1 << int(np.floor(np.log2(min(len(displacement), max_samples))))
    x = np.asarray(displacement[-n:], dtype=np.float64).copy()
    if not np.isfinite(x).all():
        return None
    x -= x[0]
    x -= x.mean()
    w = np.hanning(n)
    mag = np.abs(np.fft.rfft(x * w))[:n//2] / w.sum()
    mag[1:] *= 2.0
    f = np.arange(n//2) * fs_eff / n
    return f, mag, n


def waveform_peak_to_peak(t, displacement, index, low, high):
    """Return (peak_to_peak_nm, observed_span_s).

    Use raw count displacement in the visible interval, restricted to its
    latest continuous segment. Never treat a counter reset as an excursion.
    """
    t, x, idx = np.asarray(t), np.asarray(displacement), np.asarray(index, dtype=np.int64)
    select = np.flatnonzero((t >= low) & (t <= high) & np.isfinite(t) & np.isfinite(x))
    if len(select) < 2:
        return None
    start, end = select[0], select[-1] + 1
    tt, xx, ii = t[start:end], x[start:end], idx[start:end]
    dt, di = np.diff(tt), np.diff(ii)
    bad = (dt <= 0) | (di <= 0) | ~np.isfinite(xx[:-1]) | ~np.isfinite(xx[1:])
    if len(di) > 1:
        gap = (di[1:] > 1.5 * di[:-1]) | (di[:-1] > 1.5 * di[1:])
        gap |= (dt[1:] > 1.5 * dt[:-1]) | (dt[:-1] > 1.5 * dt[1:])
        bad[1:] |= gap
        bad[:-1] |= gap
    cut = np.flatnonzero(bad)
    if len(cut):
        tt, xx = tt[cut[-1]+1:], xx[cut[-1]+1:]
    if len(xx) < 2 or not np.isfinite(xx).all():
        return None
    pp = float(np.max(xx.astype(np.float64)) - np.min(xx.astype(np.float64)))
    return pp, float(tt[-1] - tt[0])


class Model:
    COLS = ('t', 'idx', 'raw', 'filt', 'score', 'count', 'disp')

    def __init__(self, cap=HISTORY):
        self.lock = threading.Lock()
        self.cap = cap
        self.buf = {'t': np.zeros(cap, np.float64), 'idx': np.zeros(cap, np.int64),
                    'raw': np.zeros(cap, np.int16), 'filt': np.zeros(cap, np.int16),
                    'score': np.zeros(cap, np.float32), 'count': np.zeros(cap, np.int32),
                    'disp': np.zeros(cap, np.float64)}
        self.params = None
        self.params_seq = 0
        self.device_info = None
        self.status = None
        self.fft = None
        self.fft_seq = 0
        self.texts = collections.deque(maxlen=500)
        self.frames = self.lost = self.crc_err = 0
        self.rec = False
        self._clear()

    def _clear(self):
        self.n = 0
        self.events = collections.deque(maxlen=200_000)
        self.rec_chunks, self.rec_events, self.rec_n = [], [], 0
        self.last_seq = None
        self.last_F = None
        self.last_ext = 0
        self.seg_t0 = 0.0
        self.seg_fs = None
        self.last_t = 0.0
        self.fs, self.dec = 0, 1
        self.fft_contiguous = 0
        self.last_fft_wl = None

    def clear(self):
        with self.lock:
            self._clear()

    # ---------- frame dispatch (reader thread) ----------
    def handle(self, typ, pl):
        try:
            if typ == FT_DATA:
                self._on_data(pl)
            elif typ == FT_EVENT:
                self._on_event(pl)
            elif typ == FT_INFO:
                fields = pl.decode('utf-8', 'replace').split('\n')
                if len(fields) != 5 or fields[0] != '1' or any(len(v) > 200 for v in fields):
                    raise ValueError('Invalid device information')
                with self.lock:
                    self.device_info = dict(zip(('protocol', 'project', 'firmware', 'hardware', 'url'), fields))
            elif typ == FT_PARAMS:
                if len(pl) not in (PAR.size, PAR.size + 4, PAR.size + 12, PAR.size + 16):
                    raise ValueError('Unexpected parameter payload length')
                p = dict(zip(PAR_KEYS, PAR.unpack_from(pl)))
                p['hp_supported'] = len(pl) >= PAR.size + 4
                p['hp'] = struct.unpack_from('<f', pl, PAR.size)[0] if p['hp_supported'] else 0.0
                p['fft_supported'] = len(pl) >= PAR.size + 12
                p['fft_dec_supported'] = len(pl) == PAR.size + 16
                p['fft_dec'] = struct.unpack_from('<I', pl, PAR.size + 12)[0] if p['fft_dec_supported'] else 1
                p['fft_min'], p['fft_max'] = (struct.unpack_from('<ff', pl, PAR.size + 4)
                                             if p['fft_supported'] else (0.0, min(500.0, p['fs']/2)))
                with self.lock:
                    self.params = p
                    self.params_seq += 1
            elif typ == FT_STATUS:
                s = STAT.unpack_from(pl)
                with self.lock:
                    self.status = s
            elif typ in (FT_DISP_FFT, FT_DECIM_FFT):
                if typ == FT_DECIM_FFT:
                    adc_fs, fft_dec, n, peak, lo, hi = DECIM_FFT_HDR.unpack_from(pl)
                    if not 1 <= fft_dec <= 1000 or not 1000 <= adc_fs <= 80000:
                        raise ValueError('Invalid FFT sampling metadata')
                    fs = adc_fs / fft_dec
                    offset = DECIM_FFT_HDR.size
                else:
                    fs, n, peak, lo, hi = FFT_HDR.unpack_from(pl)
                    offset = FFT_HDR.size
                if not np.isfinite(fs) or fs <= 0 or n < 2 or n > 32768 or len(pl) != offset + n * 4:
                    raise ValueError('Invalid displacement FFT payload')
                mag = np.frombuffer(pl, '<f4', count=n, offset=offset).copy()
                if not np.isfinite(mag).all() or np.any(mag < 0):
                    raise ValueError('Invalid FFT amplitude')
                f = np.arange(n) * fs / (2.0 * n)
                with self.lock:
                    self.fft = (f, mag, peak, fs, lo, hi)
                    self.fft_seq += 1
            elif typ == FT_FFT:
                if not getattr(self, '_legacy_fft_warned', False):
                    self.texts.append('Legacy MCU ADC FFT ignored (mV). Flash displacement FFT firmware for nm spectra.')
                    self._legacy_fft_warned = True
            elif typ == FT_TEXT:
                self.texts.append('MCU: ' + pl.decode('utf-8', 'replace'))
        except (struct.error, ValueError) as e:
            self.texts.append(f'[parse] type {typ}: {e}')

    def _on_data(self, pl):
        seq, F, fs, dec, n = DATA_HDR.unpack_from(pl)
        if n == 0 or fs == 0 or dec == 0 or len(pl) < DATA_HDR.size + n * SMP_DT.itemsize:
            return
        a = np.frombuffer(pl, SMP_DT, count=n, offset=DATA_HDR.size)
        with self.lock:
            self.frames += 1
            if self.last_seq is not None:
                miss = (seq - self.last_seq - 1) & MASK32
                if 0 < miss < 100000:
                    self.lost += miss
            self.last_seq = seq
            d = None
            if self.last_F is not None and fs == self.seg_fs:
                d = (F - self.last_F) & MASK32
                if d >= 0x80000000:
                    d = None                      # MCU restarted its index -> new segment
            if d is None:
                self.seg_t0 = self.last_t + (1.0 / fs if self.n else 0.0)
                self.seg_fs = fs
                ext0 = 0
            else:
                ext0 = self.last_ext + d
            step = dec * np.arange(n, dtype=np.int64)
            ext = ext0 + step
            t = self.seg_t0 + ext / fs
            idx = (F + step) & MASK32
            self.last_F, self.last_ext, self.last_t = int(idx[-1]), int(ext[-1]), float(t[-1])
            wl = self.params['wl'] if self.params else 655.0
            if d is None or d != dec or dec != self.dec or wl != self.last_fft_wl:
                self.fft_contiguous = 0
            self.fft_contiguous = min(self.fft_contiguous + n, self.cap)
            self.last_fft_wl = wl
            self.fs, self.dec = fs, dec
            cnt = a['count'].astype(np.int32)
            cols = (t, idx, a['raw'].copy(), a['filt'].copy(),
                    a['score'].astype(np.float32) / 10.0, cnt,
                    cnt.astype(np.float64) * (wl / 2.0))
            self._append(cols)
            if self.rec:
                self.rec_chunks.append(cols)
                self.rec_n += n

    def _on_event(self, pl):
        idx, sign, mixed, jump, count = EVT.unpack_from(pl)
        with self.lock:
            t = float('nan')
            if self.last_F is not None and self.seg_fs:
                d = (idx - self.last_F) & MASK32
                if d >= 0x80000000:
                    d -= 1 << 32
                t = self.seg_t0 + (self.last_ext + d) / self.seg_fs
            wl = self.params['wl'] if self.params else 655.0
            ev = (t, idx, sign, mixed, jump, count, count * wl / 2.0)
            self.events.append(ev)
            if self.rec:
                self.rec_events.append(ev)

    def _append(self, cols):
        m = len(cols[0])
        if m > self.cap:
            cols = [c[-self.cap:] for c in cols]
            m = self.cap
        p = self.n % self.cap
        k = min(m, self.cap - p)
        for name, src in zip(self.COLS, cols):
            dst = self.buf[name]
            dst[p:p + k] = src[:k]
            if k < m:
                dst[:m - k] = src[k:]
        self.n += m

    def last(self, K):
        """Return the last K samples (call with lock held)."""
        K = int(min(K, self.n, self.cap))
        if K <= 0:
            return None
        start = (self.n - K) % self.cap
        out = []
        for name in self.COLS:
            b = self.buf[name]
            if start + K <= self.cap:
                out.append(b[start:start + K].copy())
            else:
                out.append(np.concatenate((b[start:], b[:start + K - self.cap])))
        return out


class Parser:
    def __init__(self, model):
        self.model = model
        self.buf = bytearray()

    def feed(self, data):
        b = self.buf
        b += data
        while True:
            i = b.find(SYNC)
            if i < 0:
                del b[:-1]
                return
            if i:
                del b[:i]
            if len(b) < 5:
                return
            ln = b[3] | (b[4] << 8)
            if ln > 8192:
                del b[:2]
                continue
            if len(b) < ln + 7:
                return
            crc = b[5 + ln] | (b[6 + ln] << 8)
            if binascii.crc_hqx(bytes(b[2:5 + ln]), 0xFFFF) == crc:
                typ, payload = b[2], bytes(b[5:5 + ln])
                del b[:7 + ln]
                self.model.handle(typ, payload)
            else:
                self.model.crc_err += 1
                del b[:2]


class SerialWorker(threading.Thread):
    def __init__(self, port, baud, model):
        super().__init__(daemon=True)
        self.model = model
        self.parser = Parser(model)
        self.alive = True
        self.wlock = threading.Lock()
        self.ser = serial.Serial()
        self.ser.port, self.ser.baudrate, self.ser.timeout = port, baud, 0.05
        self.ser.dtr = False      # do not reset / enter bootloader on open
        self.ser.rts = False
        self.ser.open()

    def run(self):
        while self.alive:
            try:
                data = self.ser.read(self.ser.in_waiting or 1)
            except (serial.SerialException, OSError) as e:
                self.model.texts.append(f'[serial] {e}')
                break
            if data:
                self.parser.feed(data)

    def send(self, line):
        with self.wlock:
            try:
                self.ser.write((line.strip() + '\n').encode('ascii'))
            except (serial.SerialException, OSError) as e:
                self.model.texts.append(f'[serial] write failed: {e}')

    def close(self):
        self.alive = False
        self.join(timeout=1.0)
        try:
            self.ser.close()
        except Exception:
            pass


def dspin(lo, hi, val, dec=2, step=1.0):
    w = QtWidgets.QDoubleSpinBox()
    w.setRange(lo, hi)
    w.setDecimals(dec)
    w.setSingleStep(step)
    w.setValue(val)
    return w


def configure_application_font(app):
    """Portable Qt5/Qt6 font setup: no QFontDatabase enumeration required."""
    font = QtGui.QFont('Courier New', 10)
    # Qt resolves a local monospace substitute when Courier New is unavailable.
    hints = getattr(QtGui.QFont, 'StyleHint', QtGui.QFont)
    font.setStyleHint(hints.Monospace)
    font.setFixedPitch(True)
    app.setFont(font)
    return font


class StableReadout(QtWidgets.QPlainTextEdit):
    """A read-only status region whose text never changes surrounding geometry."""
    def __init__(self, text='', lines=7):
        super().__init__()
        self._lines = lines
        self.setReadOnly(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setStyleSheet('QPlainTextEdit { background: transparent; border: none; padding: 0px; }')
        self.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.setWordWrapMode(QtGui.QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
        self.document().setDocumentMargin(2)
        self._update_height()
        self.setPlainText(text)

    def _update_height(self):
        self.setFixedHeight(self.fontMetrics().lineSpacing() * self._lines + 8)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.FontChange and hasattr(self, '_lines'):
            self._update_height()

    def setText(self, text):
        if text == self.toPlainText():
            return
        position = self.verticalScrollBar().value()
        self.setPlainText(text)
        self.verticalScrollBar().setValue(position)

    def text(self):
        return self.toPlainText()


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.ui_font = configure_application_font(QtWidgets.QApplication.instance())
        self.setFont(self.ui_font)
        self.setWindowTitle('OpenSMI Scope')
        self.resize(1500, 950)
        self.model = Model()
        self.worker = None
        self.running = True
        self.dirty = set()
        self.last_pseq = -1
        self.last_fft_seq = -1
        self.mcu_fft = None
        self.host_fft = None
        self.host_peak = float('nan')
        self.mcu_peak = float('nan')
        self.last_host_fft_t = 0.0
        self.host_fft_n = 0
        self.host_fft_fs = 0.0
        self.mcu_fft_fs = 0.0
        self._amplitude_data = None
        self.debounce = QtCore.QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(300)
        self.debounce.timeout.connect(self.flush_params)
        self._build_ui()
        self.refresh_ports()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(33)

    # ---------------- UI ----------------
    def _build_ui(self):
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        hl = QtWidgets.QHBoxLayout(central)
        pg.setConfigOptions(antialias=False)
        self.glw = pg.GraphicsLayoutWidget()
        self.splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setOpaqueResize(True)
        self.splitter.setHandleWidth(8)
        self.splitter.setStyleSheet(
            'QSplitter::handle:horizontal { background: palette(mid); }'
            'QSplitter::handle:horizontal:hover { background: palette(highlight); }'
        )
        hl.addWidget(self.splitter)
        self.glw.setMinimumWidth(320)
        self.splitter.addWidget(self.glw)

        self.p_sig = self.glw.addPlot(row=0, col=0, title='ADC signal (mV)')
        self.p_sig.addLegend(offset=(10, 10))
        self.c_raw = self.p_sig.plot(pen=pg.mkPen((150, 150, 150), width=1), name='raw')
        self.c_filt = self.p_sig.plot(pen=pg.mkPen((40, 140, 255), width=1.5), name='median filtered')
        ev_style = dict(pen=None, symbolSize=10, symbolPen=None)
        self.sc_up = self.p_sig.plot([], [], symbol='t1', symbolBrush=(230, 60, 60),
                                     name='up jump', **ev_style)
        self.sc_dn = self.p_sig.plot([], [], symbol='t', symbolBrush=(30, 190, 150),
                                     name='down jump', **ev_style)
        self.sc_mx = self.p_sig.plot([], [], symbol='x', symbolBrush=(250, 200, 0),
                                     name='mixed (not counted)', **ev_style)

        self.p_score = self.glw.addPlot(row=1, col=0, title='Detection score (mV; after high-pass when enabled)')
        self.c_score = self.p_score.plot(pen=pg.mkPen((160, 100, 230), width=1))
        dash = pg.mkPen((200, 200, 200), style=QtCore.Qt.DashLine)
        self.l_thp = pg.InfiniteLine(angle=0, pen=dash)
        self.l_thn = pg.InfiniteLine(angle=0, pen=dash)
        self.p_score.addItem(self.l_thp)
        self.p_score.addItem(self.l_thn)

        self.p_disp = self.glw.addPlot(row=2, col=0, title='Count displacement / smoothed estimate (nm)')
        self.p_disp.addLegend(offset=(10, 10))
        self.c_disp = self.p_disp.plot(pen=pg.mkPen((240, 160, 40), width=1),
                                       name='Count displacement', stepMode='left')
        self.c_disp_smooth = self.p_disp.plot(pen=pg.mkPen((40, 220, 210), width=2),
                                              name='Smoothed estimate', connect='finite')

        self.p_fft = self.glw.addPlot(row=3, col=0, title='Displacement spectrum (FFT block-averaged count)')
        self.p_fft.addLegend(offset=(10, 10))
        self.p_fft.setLabel('bottom', 'frequency', 'Hz')
        self.p_fft.setLabel('left', 'amplitude (nm)')
        self.c_fft_mcu = self.p_fft.plot(pen=pg.mkPen((230, 60, 60), width=1), name='MCU displacement FFT', symbol='o', symbolSize=4)
        self.c_fft_host = self.p_fft.plot(pen=pg.mkPen((40, 140, 255), width=1), name='Host displacement FFT')
        self.p_fft.setLogMode(y=True)
        self.p_fft.showGrid(x=True, y=True, alpha=0.25)

        # Identical axis widths keep linked time plots aligned in pixels too.
        for p in (self.p_sig, self.p_score, self.p_disp, self.p_fft):
            p.getAxis('left').setWidth(96)
            p.getAxis('right').setWidth(8)
        for p in (self.p_score, self.p_disp):
            p.setXLink(self.p_sig)
        for p in (self.p_sig, self.p_score, self.p_disp):
            p.showGrid(x=True, y=True, alpha=0.25)
            p.setLabel('bottom', 'time', 's')
        for p in (self.p_sig, self.p_score, self.p_disp, self.p_fft):
            p.titleLabel.setText(p.titleLabel.text, family=self.ui_font.family(), size='10pt')
            for name in ('left', 'bottom', 'right', 'top'):
                axis = p.getAxis(name)
                axis.setTickFont(self.ui_font)
                axis.setLabel(axis.labelText, units=axis.labelUnits,
                              **{'font-family': self.ui_font.family(), 'font-size': '10pt'})
            if p.legend is not None:
                for _sample, label in p.legend.items:
                    label.setText(label.text, family=self.ui_font.family(), size='10pt')
        # Downsample only the dense waveform curves, never the event markers
        for c in (self.c_raw, self.c_filt, self.c_score, self.c_disp_smooth):
            c.setDownsampling(auto=True, method='peak')
            c.setClipToView(True)

        side = QtWidgets.QWidget()
        sl = QtWidgets.QVBoxLayout(side)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidget(side)
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(220)
        self.splitter.addWidget(scroll)
        self.splitter.handle(1).setToolTip('Drag to resize the plots and controls')
        # Start near the original widths and scale both panes on window resize.
        self.splitter.setSizes([930, 540])

        # Connection
        g = QtWidgets.QGroupBox('Connection')
        f = QtWidgets.QFormLayout(g)
        self.cb_port = QtWidgets.QComboBox()
        b_ref = QtWidgets.QPushButton('Refresh')
        b_ref.clicked.connect(self.refresh_ports)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.cb_port, 1)
        row.addWidget(b_ref)
        f.addRow('Port', row)
        self.cb_baud = QtWidgets.QComboBox()
        self.cb_baud.setEditable(True)
        self.cb_baud.addItems(['921600', '2000000', '1500000', '460800', '115200'])
        f.addRow('Baud', self.cb_baud)
        self.btn_conn = QtWidgets.QPushButton('Connect')
        self.btn_conn.clicked.connect(self.toggle_connect)
        f.addRow(self.btn_conn)
        sl.addWidget(g)

        g = QtWidgets.QGroupBox('Project / device information')
        info_layout = QtWidgets.QVBoxLayout(g)
        project = QtWidgets.QLabel(f'{PROJECT_NAME} | GUI {GUI_VERSION}')
        project.setTextFormat(QtCore.Qt.PlainText)
        info_layout.addWidget(project)
        description = QtWidgets.QLabel('Open-source self-mixing interferometer')
        description.setWordWrap(True)
        info_layout.addWidget(description)
        website = QtWidgets.QPushButton('dimsmary.tech')
        website.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(PROJECT_URL)))
        info_layout.addWidget(website)
        self.lb_device_info = StableReadout('Device: not connected', lines=4)
        info_layout.addWidget(self.lb_device_info)
        query = QtWidgets.QPushButton('Query device version')
        query.clicked.connect(lambda: self.send('INFO'))
        info_layout.addWidget(query)
        sl.addWidget(g)

        # Scope
        g = QtWidgets.QGroupBox('Scope')
        f = QtWidgets.QFormLayout(g)
        self.sp_span = dspin(0.005, 600, 1.0, 3, 0.1)
        f.addRow('Time span (s)', self.sp_span)
        self.btn_run = QtWidgets.QPushButton('Pause')
        self.btn_run.clicked.connect(self.toggle_run)
        f.addRow(self.btn_run)
        self.cb_raw = QtWidgets.QCheckBox('Show raw')
        self.cb_raw.setChecked(True)
        f.addRow(self.cb_raw)
        self.ycfg = {}
        for key, label, lo, hi in (('sig', 'Signal Y', 0, 3300), ('score', 'Score Y', -200, 200),
                                   ('disp', 'Disp Y', -5000, 5000)):
            cb = QtWidgets.QCheckBox('Auto')
            cb.setChecked(True)
            a = dspin(-1e9, 1e9, lo, 1, 10)
            b = dspin(-1e9, 1e9, hi, 1, 10)
            r = QtWidgets.QHBoxLayout()
            r.addWidget(cb)
            r.addWidget(a)
            r.addWidget(b)
            f.addRow(label, r)
            self.ycfg[key] = (cb, a, b)
        self.cb_fft_log = QtWidgets.QCheckBox('FFT log Y')
        self.cb_fft_log.setChecked(True)
        self.cb_fft_log.toggled.connect(lambda on: self.p_fft.setLogMode(y=on))
        self.cb_host_fft = QtWidgets.QCheckBox('Host displacement FFT')
        self.cb_host_fft.setChecked(True)
        f.addRow(self.cb_fft_log)
        f.addRow(self.cb_host_fft)
        sl.addWidget(g)

        g = QtWidgets.QGroupBox('Displacement (count waveform)')
        f_amp = QtWidgets.QVBoxLayout(g)
        self.lb_disp_value = QtWidgets.QLabel('-- nm')
        self.lb_disp_value.setWordWrap(False)
        self.lb_disp_value.setFixedHeight(38)
        self.lb_disp_value.setStyleSheet('font-size: 24px; font-weight: bold;')
        f_amp.addWidget(self.lb_disp_value)
        self.lb_wave_amp = QtWidgets.QLabel('P-P: -- nm')
        self.lb_wave_amp.setWordWrap(False)
        self.lb_wave_amp.setFixedHeight(28)
        self.lb_wave_amp.setStyleSheet('font-size: 16px; font-weight: bold; color: #007f80;')
        f_amp.addWidget(self.lb_wave_amp)
        self.lb_wave_window = StableReadout('Peak-to-peak over the visible time window', lines=2)
        f_amp.addWidget(self.lb_wave_window)
        sl.addWidget(g)

        # Host-only controls: never sent to the MCU.
        g = QtWidgets.QGroupBox('Displacement smoothing (host only)')
        f = QtWidgets.QFormLayout(g)
        self.sp_smooth_ms = dspin(0, 1000, 2.0, 2, 0.5)
        self.sp_smooth_ms.setSpecialValueText('OFF')
        self.sp_smooth_ms.setKeyboardTracking(False)
        f.addRow('Window (ms, 0=OFF)', self.sp_smooth_ms)
        self.cb_smooth_mode = QtWidgets.QComboBox()
        self.cb_smooth_mode.addItems(['Trailing mean (live)', 'Centered mean (delayed)'])
        f.addRow('Mode', self.cb_smooth_mode)
        self.cb_disp_count = QtWidgets.QCheckBox('Show count displacement')
        self.cb_disp_count.setChecked(True)
        f.addRow(self.cb_disp_count)
        self.lb_smooth = StableReadout('-', lines=4)
        f.addRow(self.lb_smooth)
        note = QtWidgets.QLabel('Interpolated values are estimates. Smoothing does not add measured sub-fringe resolution.')
        note.setWordWrap(True)
        f.addRow(note)
        self.sp_smooth_ms.valueChanged.connect(self.refresh_smoothing)
        self.cb_smooth_mode.currentIndexChanged.connect(self.refresh_smoothing)
        self.cb_disp_count.toggled.connect(self.refresh_smoothing)
        sl.addWidget(g)

        # FFT range is stored on the MCU; host length is local to this GUI.
        fft_group = QtWidgets.QGroupBox('Displacement FFT')
        fft_form = QtWidgets.QFormLayout(fft_group)
        self.cb_fft_samples = QtWidgets.QComboBox()
        self.cb_fft_samples.addItems(['1024', '2048', '4096', '8192', '16384', '32768', '65536'])
        self.cb_fft_samples.setCurrentText('4096')
        self.cb_fft_samples.currentTextChanged.connect(self.refresh_fft_views)
        self.lb_fft_peak = QtWidgets.QLabel('MCU peak: -- Hz\nHost peak: -- Hz')
        self.lb_fft_peak.setWordWrap(False)
        self.lb_fft_peak.setFixedHeight(56)
        self.lb_fft_peak.setStyleSheet('font-size: 16px; font-weight: bold;')
        fft_form.addRow(self.lb_fft_peak)
        fft_form.addRow('Host FFT samples', self.cb_fft_samples)
        self.lb_fft_info = StableReadout('Waiting for displacement data', lines=7)
        fft_form.addRow(self.lb_fft_info)
        sl.addWidget(fft_group)

        # Parameters
        g = QtWidgets.QGroupBox('Reconstruction / filter (live)')
        f = QtWidgets.QFormLayout(g)
        self.pw = {}
        for key, label, kind, lo, hi, step, dec in PARAM_UI:
            if kind == 'int':
                w = QtWidgets.QSpinBox()
                w.setRange(int(lo), int(hi))
                w.setSingleStep(int(step))
            else:
                w = dspin(lo, hi, lo, dec, step)
            w.setKeyboardTracking(False)
            if key == 'fft_max':
                w.setValue(500)
            w.valueChanged.connect(lambda _v, k=key: self.on_param_changed(k))
            (fft_form if key in ('fft_min', 'fft_max', 'fft_dec') else f).addRow(label, w)
            self.pw[key] = w
            if key in ('hp', 'fft_min', 'fft_max', 'fft_dec'):
                w.setEnabled(False)  # enable only after compatible MCU replies
        self.cb_pol = QtWidgets.QComboBox()
        self.cb_pol.addItems(['+1 (up jump = +1)', '-1 (up jump = -1)'])
        self.cb_pol.currentIndexChanged.connect(lambda _i: self.on_param_changed('pol'))
        f.addRow('Polarity', self.cb_pol)
        self.cb_stream = QtWidgets.QCheckBox('Streaming on')
        self.cb_stream.toggled.connect(lambda _b: self.on_param_changed('stream'))
        f.addRow(self.cb_stream)
        grid = QtWidgets.QGridLayout()
        buttons = [('Read from MCU', lambda: self.send('GET')), ('Save to flash', lambda: self.send('SAVE')),
                   ('Load defaults', lambda: self.send('DEFAULT')), ('Reset count', lambda: self.send('RESET')),
                   ('MCU FFT (single)', lambda: self.send('FFT'))]
        for i, (txt, fn) in enumerate(buttons):
            b = QtWidgets.QPushButton(txt)
            b.clicked.connect(fn)
            grid.addWidget(b, i // 2, i % 2)
        self.cb_fft_auto = QtWidgets.QCheckBox('MCU FFT auto')
        self.cb_fft_auto.toggled.connect(lambda on: self.send(f'FFTAUTO {1 if on else 0}'))
        grid.addWidget(self.cb_fft_auto, 2, 1)
        f.addRow(grid)
        sl.addWidget(g)

        # Record / export
        g = QtWidgets.QGroupBox('Record / export')
        v = QtWidgets.QVBoxLayout(g)
        self.btn_rec = QtWidgets.QPushButton('Start recording')
        self.btn_rec.setCheckable(True)
        self.btn_rec.toggled.connect(self.toggle_rec)
        self.lb_rec = QtWidgets.QLabel('Not recording (export uses RAM history)')
        v.addWidget(self.btn_rec)
        v.addWidget(self.lb_rec)
        for txt, fn in (('Export waveform CSV', self.export_wave), ('Export events CSV', self.export_events),
                        ('Export FFT CSV', self.export_fft), ('Clear history', self.clear_history)):
            b = QtWidgets.QPushButton(txt)
            b.clicked.connect(fn)
            v.addWidget(b)
        sl.addWidget(g)

        # Status / log
        g = QtWidgets.QGroupBox('Status')
        v = QtWidgets.QVBoxLayout(g)
        self.lb_stat = QtWidgets.QLabel('-')
        self.lb_stat.setFont(self.ui_font)
        v.addWidget(self.lb_stat)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)
        self.log.setFixedHeight(140)
        v.addWidget(self.log)
        sl.addWidget(g)
        sl.addStretch(1)
        self.cb_host_fft.toggled.connect(self.refresh_fft_views)
        self.p_sig.sigXRangeChanged.connect(self.update_wave_amplitude)

    # ---------------- serial ----------------
    def refresh_ports(self):
        self.cb_port.clear()
        for p in serial.tools.list_ports.comports():
            self.cb_port.addItem(f'{p.device} - {p.description}', p.device)

    def toggle_connect(self):
        if self.worker:
            self.worker.close()
            self.worker = None
            self.btn_conn.setText('Connect')
            with self.model.lock:
                self.model.device_info = None
            self.lb_device_info.setText('Device: not connected')
            return
        port = self.cb_port.currentData() or self.cb_port.currentText()
        try:
            self.worker = SerialWorker(port, int(self.cb_baud.currentText()), self.model)
        except (serial.SerialException, ValueError, OSError) as e:
            QtWidgets.QMessageBox.warning(self, 'Serial', str(e))
            self.worker = None
            return
        with self.model.lock:
            self.model.device_info = None
        self.lb_device_info.setText('Device: waiting for version reply')
        self.worker.start()
        self.btn_conn.setText('Disconnect')
        self.send('GET')
        self.send('INFO')
        QtCore.QTimer.singleShot(1500, lambda: self.send('GET'))

    def send(self, line):
        if self.worker:
            self.worker.send(line)
            self.log.appendPlainText('> ' + line)

    # ---------------- params ----------------
    def on_param_changed(self, key):
        self.dirty.add(key)
        self.debounce.start()
        if key in ('fft_min', 'fft_max', 'fft_dec'):
            self.refresh_fft_views()

    def param_value(self, k):
        if k == 'pol':
            return -1 if self.cb_pol.currentIndex() == 1 else 1
        if k == 'stream':
            return 1 if self.cb_stream.isChecked() else 0
        return self.pw[k].value()

    def flush_params(self):
        for k in sorted(self.dirty):
            self.send(f'SET {k} {self.param_value(k)}')
        self.dirty.clear()

    def load_params_to_ui(self, p):
        self.pw['fft_dec'].setEnabled(p.get('fft_dec_supported', False))
        self.pw['fft_dec'].setToolTip('Independent FFT block-average ratio, relative to ADC rate. '
                                    '1 = bypass. ADC/count processing is unchanged. '
                                    'Host approximates this from received samples; capture windows differ.')
        self.pw['hp'].setEnabled(p.get('hp_supported', False))
        for key in ('fft_min', 'fft_max'):
            self.pw[key].setEnabled(p.get('fft_supported', False))
        self.pw['hp'].setToolTip('0 = bypass. Applied before threshold/group counting. '
                               'Firmware clamps cutoff to min(2000 Hz, sample rate / 5). '
                               'Changing cutoff discards the unfinished event group.')
        for k, w in self.pw.items():
            w.blockSignals(True)
            if k == 'hp':
                w.setMaximum(min(2000.0, 0.2 * p['fs']))
            elif k in ('fft_min', 'fft_max'):
                w.setMaximum(p['fs'] / (2 * max(p.get('fft_dec', 1), 1)) - (1 if k == 'fft_min' else 0))
            elif k == 'fft_dec':
                w.setMaximum(min(1000, p['fs'] // 2))
            w.setValue(float(p[k]) if isinstance(w, QtWidgets.QDoubleSpinBox) else int(p[k]))
            w.blockSignals(False)
        self.cb_pol.blockSignals(True)
        self.cb_pol.setCurrentIndex(1 if p['pol'] < 0 else 0)
        self.cb_pol.blockSignals(False)
        self.cb_stream.blockSignals(True)
        self.cb_stream.setChecked(bool(p['stream']))
        self.cb_stream.blockSignals(False)
        self.refresh_fft_views()

    # ---------------- run / record ----------------
    def toggle_run(self):
        self.running = not self.running
        self.btn_run.setText('Pause' if self.running else 'Run')
        if not self.running:                 # load whole RAM history for browsing
            with self.model.lock:
                data = self.model.last(self.model.cap)
                evs = list(self.model.events)
            if data is not None:
                self.draw(data, evs, follow=False)

    def toggle_rec(self, on):
        with self.model.lock:
            if on:
                self.model.rec_chunks, self.model.rec_events, self.model.rec_n = [], [], 0
            self.model.rec = on
        self.btn_rec.setText('Stop recording' if on else 'Start recording')

    def clear_history(self):
        self.model.clear()
        self.lb_smooth.setText('-')
        self._amplitude_data = None
        self.update_wave_amplitude()
        self.refresh_fft_views()
        for c in (self.c_raw, self.c_filt, self.c_score, self.c_disp, self.c_disp_smooth):
            c.setData([], [])

    def refresh_smoothing(self, *_args):
        # Parameter changes also redraw paused history without resetting zoom.
        with self.model.lock:
            fs, dec = self.model.fs, self.model.dec
            n = ((self.sp_span.value() + self.sp_smooth_ms.value() / 1000.0)
                 * fs / max(dec, 1) + 4) if self.running else self.model.cap
            data = self.model.last(n)
            evs = list(self.model.events)
        if data is not None:
            self.draw(data, evs, follow=self.running)

    def update_wave_amplitude(self, *_args):
        data = self._amplitude_data
        result = None
        if data is not None and len(data[6]) and np.isfinite(data[6][-1]):
            self.lb_disp_value.setText(f'{data[6][-1]:+,.2f} nm')
        else:
            self.lb_disp_value.setText('-- nm')
        if data is not None:
            lo, hi = self.p_sig.viewRange()[0]
            result = waveform_peak_to_peak(data[0], data[6], data[1], lo, hi)
        if result is None:
            self.lb_wave_amp.setText('P-P: -- nm')
            self.lb_wave_window.setText('Waiting for a continuous visible waveform')
            return
        pp, span = result
        self.lb_wave_amp.setText(f'P-P: {pp:,.2f} nm')
        self.lb_wave_window.setText(f'Visible count waveform: {span * 1000:.2f} ms\n'
                                    'Peak-to-peak; independent of smoothing')

    # ---------------- drawing ----------------
    def _apply_y(self, plot, key):
        cb, lo, hi = self.ycfg[key]
        if cb.isChecked():
            plot.enableAutoRange(axis='y')
            plot.setAutoVisible(y=True)
        else:
            plot.setYRange(lo.value(), hi.value(), padding=0)

    def draw(self, data, evs, follow=True):
        t, idx, raw, filt, score, cnt, disp = data
        self._amplitude_data = data
        if len(t) < 2:
            self.update_wave_amplitude()
            return
        if self.cb_raw.isChecked():
            self.c_raw.setData(t, raw)
        else:
            self.c_raw.setData([], [])
        self.c_filt.setData(t, filt)
        self.c_score.setData(t, score)
        self.c_disp.setVisible(self.cb_disp_count.isChecked())
        self.c_disp.setData(t, disp)
        w = self.sp_smooth_ms.value()
        centered = self.cb_smooth_mode.currentIndex() == 1
        smooth = smooth_displacement(t, disp, w, centered, idx)
        if w > 0:
            self.c_disp_smooth.setData(t, smooth, connect='finite')
            finite = np.flatnonzero(np.isfinite(smooth))
            if len(finite) and (centered or finite[-1] == len(t) - 1):
                j = finite[-1]
                age_ms = (t[-1] - t[j]) * 1000.0
                mode_info = (f'Latest estimate is {age_ms:.2f} ms behind live data.' if centered
                             else f'Approx. signal delay: {w / 2:.2f} ms.')
                self.lb_smooth.setText(f'Count: {disp[-1]:+.2f} nm\n'
                                       f'Estimate: {smooth[j]:+.2f} nm\n' + mode_info)
            else:
                self.lb_smooth.setText('Waiting for a full continuous window.')
        else:
            self.c_disp_smooth.setData([], [])
            self.lb_smooth.setText(f'OFF | Count: {disp[-1]:+.2f} nm')
        t0, t1 = (t[-1] - self.sp_span.value(), t[-1]) if follow else (t[0], t[-1])
        if follow:
            self.p_sig.setXRange(t0, t1, padding=0)
        pts = {1: ([], []), -1: ([], []), 0: ([], [])}
        for e in evs:
            te = e[0]
            if not (t0 <= te <= t1):
                continue
            k = min(int(np.searchsorted(t, te)), len(t) - 1)
            key = 0 if e[3] else (1 if e[2] > 0 else -1)
            pts[key][0].append(te)
            pts[key][1].append(float(filt[k]))
        self.sc_up.setData(*pts[1])
        self.sc_dn.setData(*pts[-1])
        self.sc_mx.setData(*pts[0])
        self._apply_y(self.p_sig, 'sig')
        self._apply_y(self.p_score, 'score')
        self._apply_y(self.p_disp, 'disp')
        self.update_wave_amplitude()

    def refresh_fft_views(self, *_args):
        lo = self.pw['fft_min'].value()
        hi = self.pw['fft_max'].value()
        if hi <= lo:
            self.lb_fft_info.setText('FFT high must exceed FFT low.')
            self.lb_fft_peak.setText('MCU peak: -- Hz\nHost peak: -- Hz')
            return
        self.p_fft.setXRange(lo, hi, padding=0)
        # Plot only actual in-band bins: never draw a segment to an off-screen bin.
        if self.mcu_fft is not None:
            mf, mm = self.mcu_fft
            keep = (mf > 0) & (mf >= lo) & (mf <= hi)
            self.c_fft_mcu.setData(mf[keep], np.maximum(mm[keep], 1e-12))
            self.c_fft_mcu.setSymbol('o' if np.count_nonzero(keep) <= 64 else None)
        if self.host_fft is not None:
            hf, hm = self.host_fft
            keep = (hf > 0) & (hf >= lo) & (hf <= hi)
            self.c_fft_host.setData(hf[keep], np.maximum(hm[keep], 1e-12))
        self.p_fft.enableAutoRange(axis='y')
        self.p_fft.setAutoVisible(y=True)
        if self.cb_host_fft.isChecked():
            with self.model.lock:
                stream_dec = max(self.model.dec, 1)
                fs_stream = self.model.fs / stream_dec
                fft_dec = max(self.pw['fft_dec'].value(), 1)
                ratio = max(1.0, fft_dec / stream_dec)
                needed = int(np.ceil(int(self.cb_fft_samples.currentText()) * ratio))
                n = min(needed, self.model.fft_contiguous, self.model.cap)
                data = self.model.last(n)
            averaged = fft_block_average(data[6] if data is not None else [], ratio)
            self.compute_host_fft(averaged, fs_stream / ratio)
        else:
            self.host_fft = None
            self.host_fft_n = 0
            self.host_peak = float('nan')
            self.c_fft_host.setData([], [])
        self.mcu_peak = (peak_in_band(*self.mcu_fft, lo, hi) if self.mcu_fft is not None
                         else float('nan'))
        def freq_text(value):
            return f'{value:.3f} Hz' if np.isfinite(value) else '-- Hz'
        self.lb_fft_peak.setText(f'MCU peak: {freq_text(self.mcu_peak)}\n'
                                 f'Host peak: {freq_text(self.host_peak)}')
        notes = []
        with self.model.lock:
            adc_fs, stream_dec = self.model.fs, max(self.model.dec, 1)
            params = dict(self.model.params or {})
        requested_dec = max(self.pw['fft_dec'].value(), 1)
        if adc_fs:
            eff = adc_fs / requested_dec
            notes.append(f'FFT target: {eff:.3f} S/s, D={requested_dec}; MCU T={1024/eff:.3f} s')
            if requested_dec < stream_dec:
                notes.append('Host limited by stream rate; reduce Stream decimation to match MCU rate.')
            if self.mcu_fft is not None and not np.isclose(self.mcu_fft_fs, eff, rtol=1e-6):
                notes.append('MCU spectrum uses old settings: request a new FFT capture.')
        if params.get('fft_dec', 1) != requested_dec:
            notes.append('FFT decimation change pending MCU readback.')
        notes.append('Block-average FFT; MCU / host capture times may differ.')
        if self.mcu_fft is not None:
            n = 2 * len(self.mcu_fft[0])
            notes.append(f'MCU: df={self.mcu_fft_fs/n:.3f} Hz, T={n/self.mcu_fft_fs:.3f} s')
            if not np.isfinite(self.mcu_peak):
                notes.append('MCU peak unresolved: too few bins, first-bin peak, or no AC signal.')
        if self.host_fft_n:
            notes.append(f'Host: df={self.host_fft_fs/self.host_fft_n:.3f} Hz, '
                         f'T={self.host_fft_n/self.host_fft_fs:.3f} s')
            if hi > self.host_fft_fs / 2:
                notes.append(f'Host Nyquist limit: {self.host_fft_fs/2:.1f} Hz')
            if not np.isfinite(self.host_peak):
                notes.append('Host peak unresolved: too few bins, first-bin peak, or no AC signal.')
        else:
            notes.append('Host: waiting for 64 averaged FFT samples' if self.cb_host_fft.isChecked()
                         else 'Host FFT disabled')
        self.lb_fft_info.setText('\n'.join(notes))

    def compute_host_fft(self, displacement, fs_eff):
        result = displacement_spectrum(displacement, fs_eff, int(self.cb_fft_samples.currentText()))
        if result is None:
            self.host_fft = None
            self.host_fft_n = 0
            self.host_peak = float('nan')
            self.c_fft_host.setData([], [])
            return
        f, mag, n = result
        self.host_fft = (f, mag)
        self.host_fft_n, self.host_fft_fs = n, fs_eff
        keep = (f > 0) & (f >= self.pw['fft_min'].value()) & (f <= self.pw['fft_max'].value())
        self.c_fft_host.setData(f[keep], np.maximum(mag[keep], 1e-12))
        self.host_peak = peak_in_band(f, mag, self.pw['fft_min'].value(), self.pw['fft_max'].value())

    def tick(self):
        m = self.model
        now = time.monotonic()
        with m.lock:
            device_info = dict(m.device_info) if m.device_info else None
        if device_info:
            self.lb_device_info.setText(f"Device: {device_info['project']}\n"
                                       f"Firmware: {device_info['firmware']}\n"
                                       f"Hardware: {device_info['hardware']}\n"
                                       f"Website: {device_info['url']}")
        with m.lock:
            params, pseq, st = m.params, m.params_seq, m.status
            fs, dec = m.fs, m.dec
            fft = m.fft if m.fft_seq != self.last_fft_seq else None
            fseq = m.fft_seq
            info = (m.frames, m.lost, m.crc_err, m.n, m.rec_n, len(m.events))
            data, evs = None, []
            if self.running and fs:
                data = m.last((self.sp_span.value() + self.sp_smooth_ms.value() / 1000.0)
                              * fs / max(dec, 1) + 4)
                evs = list(itertools.islice(reversed(m.events), 4000))
        while m.texts:
            self.log.appendPlainText(m.texts.popleft())

        if params and pseq != self.last_pseq:
            self.last_pseq = pseq
            if not self.dirty and not self.debounce.isActive():
                self.load_params_to_ui(params)
            self.l_thp.setValue(params['thr'])
            self.l_thn.setValue(-params['thr'])
        if fft is not None:
            self.last_fft_seq = fseq
            f, mag, peak, fs_fft, _lo, _hi = fft
            self.mcu_fft = (f, mag)
            self.mcu_fft_fs = fs_fft
            self.mcu_peak = peak
            self.refresh_fft_views()
        if data is not None:
            self.draw(data, evs, follow=True)
            if now - self.last_host_fft_t > 0.25:
                self.last_host_fft_t = now
                self.refresh_fft_views()

        frames, lost, crc, n, rec_n, nev = info
        lines = [f'fs {fs} Hz  dec {dec}  stream {fs / max(dec, 1):.0f} S/s',
                 f'frames {frames}  lost {lost}  crc err {crc}',
                 f'history {n} samples  events {nev}']
        if st:
            cnt, evn, mixed, ovf, drop, dnm = st
            lines += [f'count {cnt:+d}   disp {dnm:+.1f} nm',
                      f'MCU events {evn}  mixed {mixed}',
                      f'MCU stream drop {drop}  ADC ovf {ovf}']
        lines.append(f'FFT peak  MCU {self.mcu_peak:.2f} Hz  host {self.host_peak:.2f} Hz')
        self.lb_stat.setText('\n'.join(lines))
        if m.rec:
            self.lb_rec.setText(f'Recording... {rec_n} samples')

    # ---------------- export ----------------
    def _ask(self, title, name):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, title, name, 'CSV (*.csv)')
        return path

    def export_wave(self):
        path = self._ask('Export waveform', 'smi_wave.csv')
        if not path:
            return
        with self.model.lock:
            if self.model.rec_chunks:
                cols = [np.concatenate(c) for c in zip(*self.model.rec_chunks)]
            else:
                cols = self.model.last(self.model.cap)
        if cols is None:
            QtWidgets.QMessageBox.information(self, 'Export', 'No data.')
            return
        w = self.sp_smooth_ms.value()
        centered = self.cb_smooth_mode.currentIndex() == 1
        smoothed = smooth_displacement(cols[0], cols[6], w, centered, cols[1])
        output = list(cols) + [smoothed, np.full(len(smoothed), w),
                               np.full(len(smoothed), int(centered))]
        np.savetxt(path, np.column_stack(output), delimiter=',', comments='',
                   header=('time_s,mcu_index,raw_mV,filtered_mV,jump_score_mV,count,displacement_nm,'
                           'displacement_smoothed_nm,smooth_window_ms,smooth_centered'),
                   fmt=['%.7f', '%d', '%d', '%d', '%.1f', '%d', '%.2f', '%.4f', '%.2f', '%d'])
        self.log.appendPlainText(f'Saved {path}')

    def export_events(self):
        path = self._ask('Export events', 'smi_events.csv')
        if not path:
            return
        with self.model.lock:
            evs = list(self.model.rec_events) if self.model.rec_events else list(self.model.events)
        with open(path, 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f)
            w.writerow(['time_s', 'mcu_index', 'jump_sign', 'status', 'jump_mV', 'count_after', 'displacement_nm'])
            for t, idx, sign, mixed, jump, cnt, dnm in evs:
                w.writerow([f'{t:.7f}', idx, sign, 'review_mixed_polarities' if mixed else 'accepted',
                            f'{jump:.2f}', cnt, f'{dnm:.2f}'])
        self.log.appendPlainText(f'Saved {path}')

    def export_fft(self):
        path = self._ask('Export FFT', 'smi_fft.csv')
        if not path:
            return
        a = self.mcu_fft if self.mcu_fft else ([], [])
        b = self.host_fft if self.host_fft else ([], [])
        lo, hi = self.pw['fft_min'].value(), self.pw['fft_max'].value()
        def in_band(pair):
            f, mag = map(np.asarray, pair)
            keep = (f > 0) & (f >= lo) & (f <= hi)
            return f[keep], mag[keep]
        a, b = in_band(a), in_band(b)
        with open(path, 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f)
            w.writerow(['mcu_freq_Hz', 'mcu_amp_nm', 'host_freq_Hz', 'host_amp_nm'])
            for r in itertools.zip_longest(a[0], a[1], b[0], b[1], fillvalue=''):
                w.writerow(r)
        self.log.appendPlainText(f'Saved {path}')

    def closeEvent(self, ev):
        if self.worker:
            self.worker.close()
        super().closeEvent(ev)


def main():
    app = QtWidgets.QApplication(sys.argv)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()