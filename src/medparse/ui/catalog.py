# SPDX-License-Identifier: Apache-2.0
"""Static facts for the local UI: banner, samples, and OCR availability."""

from __future__ import annotations

import importlib.util
import shutil

LOCAL_BANNER = "Runs locally on your machine — no files leave this computer"

UI_INSTALL_HINT = "The local UI is not installed. Install it with: pip install 'medparse[ui]'"

# Built-in samples rendered on demand by medparse.synthetic.render_demo.
SAMPLE_SPECS: list[dict[str, str]] = [
    {
        "id": "lab_pdf",
        "label": "Synthetic lab PDF",
        "kind": "document",
        "detail": "Digital PDF. The text layer is read on this machine.",
    },
    {
        "id": "discharge_png",
        "label": "Scanned discharge PNG",
        "kind": "document",
        "detail": "Synthetic page image, read with the OCR engine you pick.",
    },
    {
        "id": "ecg_csv",
        "label": "ECG CSV",
        "kind": "ecg",
        "detail": "Synthetic waveform the printout was drawn from. Not a diagnosis.",
    },
    {
        "id": "ecg_printout",
        "label": "ECG printout",
        "kind": "ecg",
        "detail": "Experimental digitizer on a synthetic strip. Not a diagnostic tool.",
    },
]


def engine_catalog() -> list[dict[str, object]]:
    """OCR choices for the picker, including which engines can run here.

    ``auto`` and ``off`` are modes. The named engines are registered backends.
    Availability is a local check (binary on PATH, or the optional package
    installed). It does not download weights.
    """

    tesseract = _tesseract_available()
    doctr = _module_available("doctr")
    paddle = _module_available("paddleocr")
    tesseract_detail = (
        "Tesseract is on PATH."
        if tesseract
        else "The tesseract binary is not on PATH. Digital PDFs still parse with Auto or Off."
    )
    return [
        {
            "id": "auto",
            "label": "Auto",
            "available": True,
            "detail": "Use the text layer. OCR with Tesseract only when that layer is thin.",
        },
        {
            "id": "off",
            "label": "Off",
            "available": True,
            "detail": "Do not OCR. Digital PDFs with a text layer.",
        },
        {
            "id": "force",
            "label": "Force Tesseract",
            "available": tesseract,
            "detail": "OCR every page with Tesseract. " + tesseract_detail,
        },
        {
            "id": "tesseract",
            "label": "Tesseract",
            "available": tesseract,
            "detail": tesseract_detail,
        },
        {
            "id": "doctr",
            "label": "docTR",
            "available": doctr,
            "detail": (
                "Installed. First use downloads model weights, the same as the CLI."
                if doctr
                else "Not installed. pip install 'medparse[doctr]'."
            ),
        },
        {
            "id": "paddleocr",
            "label": "PaddleOCR",
            "available": paddle,
            "detail": (
                "Installed. First use downloads model weights, the same as the CLI."
                if paddle
                else "Not installed. pip install 'medparse[paddle]'."
            ),
        },
    ]


def _tesseract_available() -> bool:
    if importlib.util.find_spec("pytesseract") is None:
        return False
    return shutil.which("tesseract") is not None


def _module_available(name: str) -> bool:
    return importlib.util.find_spec(name) is not None
