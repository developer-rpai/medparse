# SPDX-License-Identifier: Apache-2.0
"""Draw a synthetic ECG printout. Used by the sample generator, not by parsing."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def synthesize_ecg(
    *,
    fs: int = 250,
    duration_s: float = 10.0,
    hr_bpm: float = 72.0,
    jitter_s: float = 0.01,
    seed: int = 0,
) -> np.ndarray:
    """Build a single-lead PQRST train. Jitter is synthetic RR variation, not a diagnosis."""

    rng = np.random.default_rng(seed)
    n = int(fs * duration_s)
    t = np.arange(n) / fs
    signal = np.zeros(n)
    beat = 0.35
    rr = 60.0 / hr_bpm
    while beat < duration_s - 0.25:
        signal += _pqrst(t, beat)
        beat += rr + float(rng.normal(0, jitter_s))
    signal += 0.04 * np.sin(2 * np.pi * 0.18 * t)
    signal += rng.normal(0, 0.008, size=n)
    return signal


def render_printout(
    path: str | Path,
    signal: np.ndarray,
    *,
    fs: int,
    header_lines: list[str],
    px_per_mm: int = 8,
) -> None:
    """Render a red-grid strip under a text header.

    ``px_per_mm`` of 8 gives 200 px/s at 25 mm/s. The signal is resampled to
    one sample per pixel column so the digitizer can recover it.
    """

    target_fs = 25 * px_per_mm
    resampled = _resample(signal, fs, target_fs)
    width = int(resampled.size)
    grid_h = 40 * px_per_mm
    font = _font(22)
    small = _font(18)
    line_h = 30
    header_h = 24 + line_h * max(len(header_lines), 1)
    image = Image.new("RGB", (width + 40, header_h + grid_h + 20), "white")
    draw = ImageDraw.Draw(image)
    y = 16
    for index, line in enumerate(header_lines):
        draw.text((20, y), line, fill="black", font=font if index == 0 else small)
        y += line_h
    x0, y0 = 20, header_h
    _draw_grid(draw, x0, y0, width, grid_h, px_per_mm)
    baseline = y0 + grid_h / 2
    px_per_mv = 10 * px_per_mm
    points = [(x0 + index, baseline - float(value) * px_per_mv) for index, value in enumerate(resampled)]
    if len(points) >= 2:
        draw.line(points, fill="black", width=2)
    image.save(path)


def _draw_grid(draw: ImageDraw.ImageDraw, x0: int, y0: int, width: int, height: int, px: int) -> None:
    minor = (255, 214, 214)
    major = (240, 150, 150)
    for x in range(0, width, px):
        color = major if x % (5 * px) == 0 else minor
        draw.line([(x0 + x, y0), (x0 + x, y0 + height)], fill=color, width=1)
    for y in range(0, height, px):
        color = major if y % (5 * px) == 0 else minor
        draw.line([(x0, y0 + y), (x0 + width, y0 + y)], fill=color, width=1)


def _pqrst(t: np.ndarray, center: float) -> np.ndarray:
    def gauss(mu: float, sigma: float, amp: float) -> np.ndarray:
        return amp * np.exp(-0.5 * ((t - mu) / sigma) ** 2)

    return (
        gauss(center - 0.16, 0.020, 0.12)
        + gauss(center - 0.045, 0.010, -0.12)
        + gauss(center, 0.012, 1.05)
        + gauss(center + 0.035, 0.012, -0.22)
        + gauss(center + 0.22, 0.040, 0.28)
    )


def _resample(signal: np.ndarray, fs_in: int, fs_out: int) -> np.ndarray:
    values = np.asarray(signal, dtype=float)
    if fs_in == fs_out:
        return values
    duration = (len(values) - 1) / fs_in
    n_out = int(duration * fs_out) + 1
    src_t = np.arange(len(values)) / fs_in
    dst_t = np.arange(n_out) / fs_out
    return np.interp(dst_t, src_t, values)


def _font(size: int) -> ImageFont.ImageFont:
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ):
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default()
