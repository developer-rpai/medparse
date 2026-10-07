# SPDX-License-Identifier: Apache-2.0
"""Layout-aware text cleanup for OCR and embedded PDF text."""

from __future__ import annotations

import re
import statistics

from medparse.ocr.base import WordBox
from medparse.types import BBox


def cleanup_text(text: str) -> str:
    """Normalize whitespace, dashes, and line-break hyphenation."""

    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = cleaned.replace("\x0c", "\n").replace("\u00a0", " ")
    cleaned = cleaned.replace("—", "-").replace("–", "-").replace("−", "-")
    cleaned = re.sub(r"-\n([a-z])", r"\1", cleaned)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in cleaned.splitlines()]
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def repair_line(line: str) -> str:
    """Light repairs that show up constantly on clinical OCR."""

    text = cleanup_text(line)
    text = re.sub(r"(\d)\s+\.\s+(\d)", r"\1.\2", text)
    # Tesseract often reads a decimal point as ":." or ")." inside a reference range.
    text = re.sub(r"(\d)[):;]\.(\d)", r"\1.\2", text)
    text = re.sub(r"(\d)\.[):;](\d)", r"\1.\2", text)
    text = re.sub(r"(\d)\s*/\s*(\d)", r"\1/\2", text)
    text = re.sub(r"\b([A-Za-z%]+)\s*/\s*([A-Za-z%]+)\b", r"\1/\2", text)
    text = re.sub(r"(?i)\b10\s*\*\s*3\s*/\s*u[l1]\b", "10*3/uL", text)
    text = re.sub(r"(?i)\bmm\s*hg\b", "mmHg", text)
    # "SYN- 10001" is a split hyphen, not two tokens.
    text = re.sub(r"\b([A-Za-z]{2,})-\s+(\d+)\b", r"\1-\2", text)
    return text


def lines_from_words(words: list[WordBox], *, page: int) -> list[dict]:
    """Group word boxes into reading-order lines and union their boxes."""

    usable = [word for word in words if word.text.strip()]
    if not usable:
        return []
    heights = [word.height for word in usable if word.height > 0]
    tolerance = 10.0
    if heights:
        tolerance = max(8.0, statistics.median(heights) * 0.7)
    ordered = sorted(usable, key=lambda word: (word.y, word.x))
    groups: list[list[WordBox]] = [[ordered[0]]]
    for word in ordered[1:]:
        anchor = statistics.median([item.y for item in groups[-1]])
        if abs(word.y - anchor) <= tolerance:
            groups[-1].append(word)
        else:
            groups.append([word])
    lines: list[dict] = []
    for group in groups:
        group = sorted(group, key=lambda word: word.x)
        text = repair_line(" ".join(word.text for word in group))
        if not text:
            continue
        x0 = min(word.x for word in group)
        y0 = min(word.y for word in group)
        x1 = max(word.x + word.width for word in group)
        y1 = max(word.y + word.height for word in group)
        confidence = sum(word.confidence for word in group) / len(group)
        lines.append(
            {
                "text": text,
                "page": page,
                "bbox": BBox(x=x0, y=y0, width=x1 - x0, height=y1 - y0),
                "confidence": confidence,
            }
        )
    return lines
