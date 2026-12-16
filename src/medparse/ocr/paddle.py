# SPDX-License-Identifier: Apache-2.0
"""PaddleOCR adapter. The paddleocr package is imported only when this engine runs."""

from __future__ import annotations

from typing import Any

from PIL import Image

from medparse.errors import OCRUnavailableError
from medparse.ocr.base import OCRResult, WordBox, register_engine
from medparse.ocr.cleanup import cleanup_text, lines_from_words


class PaddleOCREngine:
    name = "paddleocr"

    def __init__(self, engine: Any | None = None) -> None:
        self._engine = engine

    def recognize(self, image: Image.Image) -> OCRResult:
        engine = self._engine if self._engine is not None else _load_engine()
        rgb = image.convert("RGB")
        try:
            import numpy as np
        except ImportError as exc:  # pragma: no cover
            raise OCRUnavailableError("numpy is required to run PaddleOCR.") from exc
        # PaddleOCR reads BGR arrays, the same layout as cv2.imread.
        bgr = np.asarray(rgb)[:, :, ::-1]
        if hasattr(engine, "predict"):
            raw = engine.predict(bgr)
        else:
            raw = engine.ocr(bgr)
        words = words_from_paddle(raw, rgb.width, rgb.height)
        return _result(words, rgb.width, rgb.height)


def _load_engine() -> Any:
    try:
        from paddleocr import PaddleOCR
    except ImportError as exc:
        raise OCRUnavailableError(
            "PaddleOCR is not installed. Install the CPU build of PaddlePaddle 3.2.0, "
            "then pip install 'medparse[paddle]'. The README has the command."
        ) from exc
    try:
        return PaddleOCR(
            lang="en",
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
        )
    except TypeError:
        # PaddleOCR 2.x does not take the 3.x preprocessor switches.
        return PaddleOCR(use_angle_cls=False, lang="en", show_log=False)


def words_from_paddle(raw: Any, width: int, height: int) -> list[WordBox]:
    """Map a PaddleOCR 2.x or 3.x result onto word boxes. No model is loaded."""

    words: list[WordBox] = []
    for page in _pages(raw):
        if _is_v3(page):
            words.extend(_words_v3(page, width, height))
        elif isinstance(page, list):
            words.extend(_words_v2(page, width, height))
    return words


def _pages(raw: Any) -> list[Any]:
    if raw is None:
        return []
    if _is_v3(raw):
        return [raw]
    if isinstance(raw, list):
        return [page for page in raw if page is not None]
    return []


def _is_v3(value: Any) -> bool:
    if isinstance(value, dict):
        return "rec_texts" in value
    keys = getattr(value, "keys", None)
    if not callable(keys):
        return False
    try:
        return "rec_texts" in list(keys())
    except TypeError:
        return False


def _words_v3(page: Any, width: int, height: int) -> list[WordBox]:
    texts = list(page.get("rec_texts") or [])
    scores = list(page.get("rec_scores") or [])
    boxes = page.get("rec_boxes")
    polys = page.get("rec_polys")
    if boxes is None:
        boxes = page.get("dt_polys")
    words: list[WordBox] = []
    for index, text in enumerate(texts):
        token = str(text).strip()
        if not token:
            continue
        geometry = None
        if boxes is not None and index < len(boxes):
            geometry = boxes[index]
        elif polys is not None and index < len(polys):
            geometry = polys[index]
        x, y, box_w, box_h = _box(geometry, width, height)
        score = scores[index] if index < len(scores) else None
        words.append(
            WordBox(
                text=token,
                x=x,
                y=y,
                width=box_w,
                height=box_h,
                confidence=_confidence(score),
            )
        )
    return words


def _words_v2(lines: list[Any], width: int, height: int) -> list[WordBox]:
    words: list[WordBox] = []
    for line in lines:
        if not isinstance(line, (list, tuple)) or len(line) < 2:
            continue
        geometry, payload = line[0], line[1]
        if isinstance(payload, (list, tuple)) and payload:
            text = str(payload[0]).strip()
            score = payload[1] if len(payload) > 1 else None
        else:
            text = str(payload).strip()
            score = None
        if not text:
            continue
        x, y, box_w, box_h = _box(geometry, width, height)
        words.append(
            WordBox(
                text=text,
                x=x,
                y=y,
                width=box_w,
                height=box_h,
                confidence=_confidence(score),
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


register_engine("paddleocr", PaddleOCREngine)
