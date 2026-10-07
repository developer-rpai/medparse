# SPDX-License-Identifier: Apache-2.0
"""OCR engine protocol.

Add another backend without changing the pipeline::

    class DoctrEngine:
        name = "doctr"

        def recognize(self, image):
            ...
            return OCRResult(text=text, words=words, width=w, height=h)

    from medparse.ocr import register_engine
    register_engine("doctr", DoctrEngine)

Then call ``medparse.parse(path, ocr="doctr")``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from PIL import Image


@dataclass
class WordBox:
    text: str
    x: float
    y: float
    width: float
    height: float
    confidence: float
    page: int = 1


@dataclass
class OCRResult:
    text: str
    words: list[WordBox] = field(default_factory=list)
    width: int = 0
    height: int = 0


class OCREngine(Protocol):
    name: str

    def recognize(self, image: Image.Image) -> OCRResult:
        """Read one page image."""


_FACTORIES: dict[str, type] = {}


def register_engine(name: str, factory: type) -> None:
    """Register an OCR engine class. ``factory`` is called with no arguments."""

    _FACTORIES[name.strip().lower()] = factory


def get_engine(name: str) -> OCREngine:
    from medparse.errors import OCRUnavailableError

    key = name.strip().lower()
    factory = _FACTORIES.get(key)
    if factory is None:
        known = ", ".join(sorted(_FACTORIES)) or "(none)"
        raise OCRUnavailableError(f"Unknown OCR engine {name!r}. Registered: {known}.")
    return factory()
