# SPDX-License-Identifier: Apache-2.0
"""Errors raised by the public API."""


class MedparseError(Exception):
    """Base error for expected medparse failures."""


class UnsupportedSourceError(MedparseError):
    """The path is missing, empty, too large, or not a supported document."""


class OCRUnavailableError(MedparseError):
    """An OCR engine or its system binary is not installed."""


class ExtractionError(MedparseError):
    """Structured extraction failed."""
