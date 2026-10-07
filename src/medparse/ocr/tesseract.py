# SPDX-License-Identifier: Apache-2.0
"""Tesseract engine via pytesseract. Requires the ``tesseract`` binary."""

from __future__ import annotations

from PIL import Image

from medparse.errors import OCRUnavailableError
from medparse.ocr.base import OCRResult, WordBox, register_engine
from medparse.ocr.cleanup import cleanup_text, lines_from_words


class TesseractEngine:
    name = "tesseract"

    def __init__(self, lang: str = "eng", psm: int = 6) -> None:
        self.lang = lang
        self.psm = psm

    def recognize(self, image: Image.Image) -> OCRResult:
        try:
            import pytesseract
            from pytesseract import Output
        except ImportError as exc:  # pragma: no cover
            raise OCRUnavailableError("pytesseract is not installed.") from exc

        rgb = image.convert("RGB")
        config = f"--psm {self.psm}"
        try:
            data = pytesseract.image_to_data(
                rgb,
                lang=self.lang,
                config=config,
                output_type=Output.DICT,
            )
        except pytesseract.TesseractNotFoundError as exc:
            raise OCRUnavailableError(
                "The tesseract binary is not on PATH. Install tesseract-ocr "
                "or pass ocr='off' for digital PDFs that already have a text layer."
            ) from exc

        words: list[WordBox] = []
        count = len(data.get("text", []))
        for index in range(count):
            token = (data["text"][index] or "").strip()
            if not token:
                continue
            try:
                conf = float(data["conf"][index])
            except (TypeError, ValueError):
                continue
            if conf < 0:
                continue
            words.append(
                WordBox(
                    text=token,
                    x=float(data["left"][index]),
                    y=float(data["top"][index]),
                    width=float(data["width"][index]),
                    height=float(data["height"][index]),
                    confidence=max(0.0, min(conf / 100.0, 1.0)),
                )
            )
        if words:
            text = "\n".join(line["text"] for line in lines_from_words(words, page=1))
        else:
            try:
                text = pytesseract.image_to_string(rgb, lang=self.lang, config=config) or ""
            except pytesseract.TesseractNotFoundError as exc:
                raise OCRUnavailableError("The tesseract binary is not on PATH.") from exc
        return OCRResult(
            text=cleanup_text(text),
            words=words,
            width=rgb.width,
            height=rgb.height,
        )


register_engine("tesseract", TesseractEngine)
