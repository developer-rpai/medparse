# SPDX-License-Identifier: Apache-2.0
"""Heart rate, RR intervals, HRV, and a small QRS detector.

``method="builtin"`` is a simplified Pan-Tompkins-style energy detector written
in numpy. It is here so the package works without neurokit2. ``method="neurokit2"``
uses ``nk.ecg_peaks`` when the ecg extra is installed. ``method="auto"`` prefers
neurokit2 and falls back to the builtin detector.

These numbers are features for a table. They are not a Holter report.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from pydantic import BaseModel, Field


class ECGFeatures(BaseModel):
    heart_rate_bpm: float | None = None
    rr_intervals_ms: list[float] = Field(default_factory=list)
    mean_rr_ms: float | None = None
    sdnn_ms: float | None = None
    rmssd_ms: float | None = None
    qrs_count: int = 0
    qrs_peaks: list[int] = Field(default_factory=list)
    sampling_rate: float
    duration_s: float
    method: str
    experimental_trace: bool = False
    notes: list[str] = Field(default_factory=list)


def compute_features(
    signal: np.ndarray,
    sampling_rate: float,
    *,
    method: str = "builtin",
    experimental_trace: bool = False,
) -> ECGFeatures:
    values = np.asarray(signal, dtype=float)
    if values.ndim != 1:
        values = values.reshape(-1)
    fs = float(sampling_rate)
    if fs <= 0:
        raise ValueError("sampling_rate must be positive.")
    chosen = method
    notes: list[str] = []
    if method == "auto":
        peaks, chosen, note = _detect_auto(values, fs)
        if note:
            notes.append(note)
    elif method == "neurokit2":
        peaks = _detect_neurokit(values, fs)
        chosen = "neurokit2"
    else:
        peaks = detect_qrs(values, fs)
        chosen = "builtin"
    rr = np.diff(peaks) / fs * 1000.0 if len(peaks) >= 2 else np.array([])
    heart_rate = float(60000.0 / np.mean(rr)) if rr.size else None
    sdnn = float(np.std(rr, ddof=1)) if rr.size >= 2 else None
    successive = np.diff(rr) if rr.size >= 2 else np.array([])
    rmssd = float(np.sqrt(np.mean(successive**2))) if successive.size else None
    if experimental_trace:
        notes.append("Signal came from experimental printout digitization.")
    return ECGFeatures(
        heart_rate_bpm=None if heart_rate is None else round(heart_rate, 2),
        rr_intervals_ms=[round(float(item), 2) for item in rr],
        mean_rr_ms=None if rr.size == 0 else round(float(np.mean(rr)), 2),
        sdnn_ms=None if sdnn is None else round(sdnn, 2),
        rmssd_ms=None if rmssd is None else round(rmssd, 2),
        qrs_count=len(peaks),
        qrs_peaks=[int(item) for item in peaks],
        sampling_rate=fs,
        duration_s=round(values.size / fs, 3),
        method=chosen,
        experimental_trace=experimental_trace,
        notes=notes,
    )


def detect_qrs(signal: np.ndarray, sampling_rate: float) -> list[int]:
    """Return sample indices of likely R peaks."""

    fs = float(sampling_rate)
    x = np.asarray(signal, dtype=float)
    x = x - np.median(x)
    derivative = np.diff(x, prepend=x[0])
    energy = derivative * derivative
    window = max(1, int(0.12 * fs))
    kernel = np.ones(window) / window
    integrated = np.convolve(energy, kernel, mode="same")
    threshold = max(float(np.percentile(integrated, 92)) * 0.45, float(np.mean(integrated)))
    refractory = int(0.30 * fs)
    search = int(0.08 * fs)
    peaks: list[int] = []
    index = 1
    last = len(integrated) - 1
    while index < last:
        if (
            integrated[index] > threshold
            and integrated[index] >= integrated[index - 1]
            and integrated[index] >= integrated[index + 1]
        ):
            left = max(0, index - search)
            right = min(len(x), index + search)
            peak = left + int(np.argmax(x[left:right]))
            if not peaks or peak - peaks[-1] >= refractory:
                peaks.append(peak)
                index = peak + refractory
                continue
        index += 1
    return peaks


def features_to_row(features: ECGFeatures, *, source: str = "") -> dict[str, Any]:
    return {
        "source": source,
        "sampling_rate": features.sampling_rate,
        "duration_s": features.duration_s,
        "n_beats": features.qrs_count,
        "heart_rate_bpm": features.heart_rate_bpm,
        "mean_rr_ms": features.mean_rr_ms,
        "sdnn_ms": features.sdnn_ms,
        "rmssd_ms": features.rmssd_ms,
        "qrs_method": features.method,
        "experimental_trace": features.experimental_trace,
    }


def _detect_auto(signal: np.ndarray, fs: float) -> tuple[list[int], str, str | None]:
    try:
        peaks = _detect_neurokit(signal, fs)
    except Exception:
        return detect_qrs(signal, fs), "builtin", "neurokit2 was not used; builtin QRS detector ran."
    return peaks, "neurokit2", None


def _detect_neurokit(signal: np.ndarray, fs: float) -> list[int]:
    import neurokit2 as nk

    cleaned = nk.ecg_clean(np.asarray(signal, dtype=float), sampling_rate=fs)
    _signals, info = nk.ecg_peaks(cleaned, sampling_rate=fs)
    return [int(peak) for peak in info["ECG_R_Peaks"]]
