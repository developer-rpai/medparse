# SPDX-License-Identifier: Apache-2.0
"""Small bundled analyte dictionary.

The bare name "LDL" maps to LOINC 2089-1 (direct assay). Calculated LDL is
often reported as 13457-7; v0.1 does not try to tell those apart.
eGFR maps to 98979-8 (CKD-EPI 2021). Codes are a starter table, not a
terminology service.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from importlib.resources import files
from typing import Any


def norm_key(value: str) -> str:
    text = value.lower().replace("μ", "u").replace("µ", "u")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _levenshtein(a: str, b: str) -> int:
    if abs(len(a) - len(b)) > 2:
        return 3
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        cur = [i]
        for j, cb in enumerate(b, start=1):
            ins = cur[j - 1] + 1
            delete = prev[j] + 1
            sub = prev[j - 1] + (ca != cb)
            cur.append(min(ins, delete, sub))
        prev = cur
    return prev[-1]


@lru_cache(maxsize=1)
def table() -> list[dict[str, Any]]:
    raw = files("medparse").joinpath("data/loinc.json").read_text(encoding="utf-8")
    return json.loads(raw)


@lru_cache(maxsize=1)
def _alias_index() -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for row in table():
        names = [row["canonical"], *row.get("aliases", [])]
        for name in names:
            index[norm_key(name)] = row
    return index


def lookup_loinc(name: str, *, fuzzy: bool = True) -> dict[str, Any] | None:
    """Return the dictionary row for an analyte label, or None."""

    key = norm_key(name)
    if not key:
        return None
    index = _alias_index()
    if key in index:
        return index[key]
    if not fuzzy or len(key) < 5:
        return None
    best: dict[str, Any] | None = None
    best_distance = 3
    ties = 0
    for alias, row in index.items():
        if len(alias) < 5:
            continue
        distance = _levenshtein(key, alias)
        if distance < best_distance and distance <= 1:
            best = row
            best_distance = distance
            ties = 1
        elif distance == best_distance and distance <= 1 and row is not best:
            ties += 1
    if ties == 1:
        return best
    return None
