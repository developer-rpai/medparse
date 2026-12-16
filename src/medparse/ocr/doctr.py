# SPDX-License-Identifier: Apache-2.0
"""docTR adapter. The doctr package is imported only when this engine runs."""

from __future__ import annotations

from typing import Any

from PIL import Image

from medparse.errors import OCRUnavailableError
from medparse.ocr.base import OCRResult, WordBox, register_engine
from medparse.ocr.cleanup import cleanup_text, lines_from_words


class DoctrEngine:
    name = "doctr"

    def __init__(self, predictor: Any | None = None) -> None:
        self._predictor = predictor

    def recognize(self, image: Image.Image) -> OCRResult:
        predictor = self._predictor if self._predictor is not None else _load_predictor()
        rgb = image.convert("RGB")
        try:
            import numpy as np
        except ImportError as exc:  # pragma: no cover
            raise OCRUnavailableError("numpy is required to run docTR.") from exc
        result = predictor([np.asarray(rgb)])
        exported = result.export() if hasattr(result, "export") else result
        words = _words_from_doctr(exported, rgb.width, rgb.height)
        return _result(words, rgb.width, rgb.height)


def _load_predictor() -> Any:
    try:
        from doctr.models import ocr_predictor
    except ImportError as exc:
        raise OCRUnavailableError(
            "docTR is not installed. Install it with: pip install 'medparse[doctr]'"
        ) from exc
    return ocr_predictor(pretrained=True)


def _words_from_doctr(exported: Any, width: int, height: int) -> list[WordBox]:
    pages = exported.get("pages", []) if isinstance(exported, dict) else []
    words: list[WordBox] = []
    for page in pages:
        for block in page.get("blocks") or []:
            for line in block.get("lines") or []:
                for word in line.get("words") or []:
                    text = str(word.get("value") or word.get("text") or "").strip()
                    if not text:
                        continue
                    x, y, box_w, box_h = _box(word.get("geometry"), width, height)
                    words.append(
                        WordBox(
                            text=text,
                            x=x,
                            y=y,
                            width=box_w,
                            height=box_h,
                            confidence=_confidence(word.get("confidence")),
                        )
                    )
    return words


def _box(geometry: Any, width: int, height: int) -> tuple[float, float, float, float]:
    points = _points(geometry)
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    if max(xs + ys, default=0.0) <= 1.5:
        xs = [value * width for value in xs]
        ys = [value * height for value in ys]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    return x0, y0, max(x1 - x0, 1.0), max(y1 - y0, 1.0)


def _points(geometry: Any) -> list[tuple[float, float]]:
    if geometry is None:
        return [(0.0, 0.0)]
    try:
        seq = list(geometry)
    except TypeError:
        return [(0.0, 0.0)]
    if len(seq) >= 4 and all(_number(item) for item in seq[:4]):
        return [(float(seq[0]), float(seq[1])), (float(seq[2]), float(seq[3]))]
    points: list[tuple[float, float]] = []
    for item in seq:
        try:
            pair = list(item)
        except TypeError:
            continue
        if len(pair) >= 2 and _number(pair[0]) and _number(pair[1]):
            points.append((float(pair[0]), float(pair[1])))
    return points or [(0.0, 0.0)]


def _number(value: Any) -> bool:
    if isinstance(value, (bool, str, bytes)):
        return False
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True


def _confidence(value: Any) -> float:
    try:
        score = float(value)
    except (TypeError, ValueError):
        return 0.0
    if score > 1.0:
        score = score / 100.0
    return max(0.0, min(score, 1.0))


def _result(words: list[WordBox], width: int, height: int) -> OCRResult:
    if words:
        text = "\n".join(line["text"] for line in lines_from_words(words, page=1))
    else:
        text = ""
    return OCRResult(text=cleanup_text(text), words=words, width=width, height=height)


register_engine("doctr", DoctrEngine)
