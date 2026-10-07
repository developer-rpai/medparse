# SPDX-License-Identifier: Apache-2.0
"""ECG printout digitization (experimental) and waveform features.

Digitizing a photographed or scanned ECG page is best-effort. Prefer a WFDB
or CSV waveform when you have one. Features are a baseline for ML tables,
not a rhythm diagnosis.
"""

from medparse.ecg.digitize import DigitizedSignal, digitize_image
from medparse.ecg.features import ECGFeatures, compute_features, features_to_row
from medparse.ecg.waveform import load_waveform, save_csv

__all__ = [
    "DigitizedSignal",
    "ECGFeatures",
    "compute_features",
    "digitize_image",
    "features_to_row",
    "load_waveform",
    "save_csv",
]
