# SPDX-License-Identifier: Apache-2.0
"""Pluggable OCR. Tesseract is the default engine."""

from medparse.ocr.base import OCREngine, OCRResult, WordBox, get_engine, register_engine
from medparse.ocr.doctr import DoctrEngine
from medparse.ocr.paddle import PaddleOCREngine
from medparse.ocr.tesseract import TesseractEngine

__all__ = [
    "DoctrEngine",
    "OCREngine",
    "OCRResult",
    "PaddleOCREngine",
    "TesseractEngine",
    "WordBox",
    "get_engine",
    "register_engine",
]
