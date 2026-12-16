# SPDX-License-Identifier: Apache-2.0
"""Experimental ECG printout digitizer.

Assumptions, which are the standard paper defaults and are wrong for some devices:

* paper speed 25 mm/s
* gain 10 mm/mV
* the isoelectric line is near the median of the trace (true when most of the
  strip is baseline, which is the usual case)
* one trace column maps to one sample

The algorithm thresholds dark pixels, takes the center of the longest dark run
in each column, and estimates millimetres from the red grid spacing when the
page is still in color. Grayscale photocopies estimate the same spacing from
the darker vertical grid lines. Columns outside the inked trace are dropped:
a one-pixel margin otherwise becomes a tall spike and an extra QRS. This will
not survive handwriting, overlapping leads, or a photograph with strong
perspective. Treat the signal as experimental. It is not a rhythm diagnosis.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image
from pydantic import BaseModel, Field

from medparse.errors import MedparseError


class DigitizedSignal(BaseModel):
    sampling_rate: float
    signal_mv: list[float]
    px_per_mm: float | None = None
    experimental: bool = True
    notes: list[str] = Field(default_factory=list)

    def as_array(self) -> np.ndarray:
        return np.asarray(self.signal_mv, dtype=float)


def digitize_image(path: str | Path | Image.Image) -> DigitizedSignal:
    if isinstance(path, Image.Image):
        image = path
    else:
        with Image.open(path) as handle:
            image = handle.convert("RGB")
    return digitize_array(image)


def digitize_array(image: Image.Image) -> DigitizedSignal:
    rgb = np.asarray(image.convert("RGB"))
    gray = np.asarray(image.convert("L"))
    notes: list[str] = [
        "Experimental trace extraction. Not a diagnostic ECG conversion.",
        "Assumed 25 mm/s and 10 mm/mV.",
    ]
    # Cast before the threshold. uint8 addition wraps, and white would look "red".
    red_channel = rgb[:, :, 0].astype(np.int16)
    green_channel = rgb[:, :, 1].astype(np.int16)
    blue_channel = rgb[:, :, 2].astype(np.int16)
    red = (red_channel > 180) & (red_channel > green_channel + 30) & (red_channel > blue_channel + 30)
    px_per_mm: float | None
    if float(red.mean()) > 0.01:
        ys, xs = np.where(red)
        pad = 1
        y0 = max(0, int(ys.min()) - pad)
        y1 = min(gray.shape[0], int(ys.max()) + pad + 1)
        x0 = max(0, int(xs.min()) - pad)
        x1 = min(gray.shape[1], int(xs.max()) + pad + 1)
        gray = gray[y0:y1, x0:x1]
        red = red[y0:y1, x0:x1]
        px_per_mm = _spacing_from_mask(red)
        if px_per_mm is None:
            notes.append("Red grid was visible but spacing was not estimated.")
    else:
        px_per_mm = _spacing_from_gray(gray)
        notes.append("No red grid detected. Scale estimate uses the grayscale image.")
    if px_per_mm is None:
        px_per_mm = 10.0
        notes.append("Fell back to 10 px per mm.")
    signal = _trace_to_millivolts(gray, px_per_mm)
    if signal.size < 20:
        raise MedparseError("Could not find an ECG trace in the image.")
    sampling_rate = 25.0 * float(px_per_mm)
    notes.append(f"Estimated {px_per_mm:.2f} px/mm, sampling rate {sampling_rate:.1f} Hz.")
    return DigitizedSignal(
        sampling_rate=round(sampling_rate, 3),
        signal_mv=[round(float(value), 5) for value in signal],
        px_per_mm=round(float(px_per_mm), 3),
        notes=notes,
    )


def _trace_to_millivolts(gray: np.ndarray, px_per_mm: float) -> np.ndarray:
    dark = gray < 90
    _height, width = gray.shape
    column_y = np.full(width, np.nan)
    inked = np.zeros(width, dtype=bool)
    for x in range(width):
        idx = np.flatnonzero(dark[:, x])
        if idx.size == 0:
            # Photocopies: take the darkest pixel if it beats the column median.
            column = gray[:, x]
            darkest = int(np.argmin(column))
            if column[darkest] < np.median(column) - 25:
                column_y[x] = darkest
            continue
        column_y[x] = _longest_run_center(idx)
        inked[x] = True
    if int(inked.sum()) >= 10:
        # The crop pads one pixel past the grid. Those columns have no trace,
        # and the darkest-pixel fallback reads the top grid line as ~2 mV.
        positions = np.flatnonzero(inked)
        column_y = column_y[int(positions[0]) : int(positions[-1]) + 1]
    good = np.isfinite(column_y)
    if int(good.sum()) < 10:
        raise MedparseError("The page did not contain a dark ECG trace.")
    xs = np.arange(column_y.size)
    filled = np.interp(xs, xs[good], column_y[good])
    filled = _median_filter(filled, 3)
    baseline = float(np.median(filled))
    px_per_mv = 10.0 * px_per_mm
    return (baseline - filled) / px_per_mv


def _longest_run_center(idx: np.ndarray) -> float:
    if idx.size == 1:
        return float(idx[0])
    breaks = np.where(np.diff(idx) > 1)[0]
    starts = np.r_[0, breaks + 1]
    ends = np.r_[breaks, idx.size - 1]
    lengths = ends - starts
    best = int(np.argmax(lengths))
    run = idx[starts[best] : ends[best] + 1]
    return float(run[len(run) // 2])


def _median_filter(values: np.ndarray, width: int) -> np.ndarray:
    if width < 3 or values.size < width:
        return values
    pad = width // 2
    padded = np.pad(values, pad, mode="edge")
    out = np.empty_like(values)
    for index in range(values.size):
        out[index] = np.median(padded[index : index + width])
    return out


def _run_centers(idx: np.ndarray) -> np.ndarray:
    if idx.size == 0:
        return idx
    breaks = np.where(np.diff(idx) > 1)[0]
    starts = np.r_[0, breaks + 1]
    ends = np.r_[breaks, idx.size - 1]
    return np.array([(idx[start] + idx[end]) / 2 for start, end in zip(starts, ends, strict=True)])


def _spacing_from_mask(mask: np.ndarray) -> float | None:
    frac = mask.mean(axis=0)
    idx = np.flatnonzero(frac > 0.35)
    centers = _run_centers(idx)
    if centers.size < 4:
        return None
    gaps = np.diff(centers)
    gaps = gaps[gaps > 2]
    if gaps.size == 0:
        return None
    return float(np.median(gaps))


def _spacing_from_gray(gray: np.ndarray) -> float | None:
    """Estimate minor-grid spacing when the page is grayscale.

    Vertical grid lines are a little darker than the paper. Column means in
    the middle band of the page skip a text header, and the median gap between
    those darker columns is the spacing. Returns None when the page has no
    usable grid so the caller can fall back to 10 px/mm.
    """

    height, width = gray.shape
    if height < 10 or width < 30:
        return None
    y0 = int(height * 0.40)
    y1 = max(y0 + 1, int(height * 0.92))
    profile = gray[y0:y1].mean(axis=0).astype(float)
    darkness = _moving_max(profile, 9) - profile
    if float(darkness.max()) < 2.0:
        return None
    centers = _run_centers(np.flatnonzero(darkness > 3.0))
    if centers.size < 4:
        return None
    gaps = np.diff(centers)
    gaps = gaps[(gaps >= 4.0) & (gaps <= 20.0)]
    if gaps.size < 3:
        return None
    return float(np.median(gaps))


def _moving_max(values: np.ndarray, width: int) -> np.ndarray:
    pad = width // 2
    padded = np.pad(values, pad, mode="edge")
    windows = np.lib.stride_tricks.sliding_window_view(padded, width)
    return windows.max(axis=1)
