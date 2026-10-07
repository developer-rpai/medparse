# SPDX-License-Identifier: Apache-2.0
"""Load and save 1-D ECG waveforms.

CSV is always available. WFDB / PhysioNet records need the ``ecg`` extra
(``pip install 'medparse[ecg]'``).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np


def load_waveform(path: str | Path, *, sampling_rate: float | None = None) -> tuple[np.ndarray, float]:
    """Return ``(signal_mv, sampling_rate)``.

    CSV: a numeric column named ``signal``, ``signal_mv``, or ``ecg``, otherwise
    the first numeric column. Sampling rate comes from the ``sampling_rate``
    argument, a ``# fs=250`` comment, or the median step of a ``time_s`` column.
    """

    source = Path(path)
    suffix = source.suffix.lower()
    if suffix in {".hea", ".dat"} or _looks_like_wfdb(source):
        return _load_wfdb(source)
    if suffix == ".csv" or suffix == ".txt":
        return _load_csv(source, sampling_rate=sampling_rate)
    raise ValueError(
        f"Cannot load waveform {source.name}. Use CSV, or a WFDB header (.hea) with the ecg extra."
    )


def save_csv(path: str | Path, signal: np.ndarray, sampling_rate: float) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        handle.write(f"# fs={sampling_rate}\n")
        handle.write("# synthetic-capable export from medparse\n")
        handle.write("sample,time_s,signal_mv\n")
        for index, value in enumerate(np.asarray(signal, dtype=float)):
            handle.write(f"{index},{index / sampling_rate:.6f},{value:.6f}\n")


def _load_csv(path: Path, *, sampling_rate: float | None) -> tuple[np.ndarray, float]:
    import pandas as pd

    comments_fs = None
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.startswith("#"):
                break
            if "fs=" in line.lower():
                raw = line.lower().split("fs=", 1)[1].split()[0]
                comments_fs = float(raw)
    frame = pd.read_csv(path, comment="#")
    column = _signal_column(frame)
    signal = frame[column].astype(float).to_numpy()
    if sampling_rate is not None:
        fs = float(sampling_rate)
    elif comments_fs is not None:
        fs = comments_fs
    elif "time_s" in frame.columns and len(frame) > 2:
        step = float(np.median(np.diff(frame["time_s"].astype(float).to_numpy())))
        if step <= 0:
            raise ValueError(f"{path.name} has a non-increasing time_s column.")
        fs = 1.0 / step
    else:
        fs = 250.0
    return signal, fs


def _signal_column(frame) -> str:
    for name in ("signal_mv", "signal", "ecg", "lead", "i", "ii"):
        if name in frame.columns:
            return name
    numeric = [col for col in frame.columns if col not in {"sample", "time_s", "time"}]
    if not numeric:
        raise ValueError("CSV has no signal column.")
    return numeric[0]


def _looks_like_wfdb(path: Path) -> bool:
    if path.suffix:
        return False
    return path.with_suffix(".hea").is_file()


def _load_wfdb(path: Path) -> tuple[np.ndarray, float]:
    try:
        import wfdb
    except ImportError as exc:
        raise ValueError("Reading WFDB records requires the ecg extra: pip install 'medparse[ecg]'.") from exc
    record_name = str(path.with_suffix("")) if path.suffix else str(path)
    record = wfdb.rdrecord(record_name)
    matrix = record.p_signal if record.p_signal is not None else record.d_signal
    signal = np.asarray(matrix[:, 0], dtype=float)
    return signal, float(record.fs)
