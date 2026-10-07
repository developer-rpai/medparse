# SPDX-License-Identifier: Apache-2.0
"""Field-level precision and recall against ``*.gt.json`` siblings.

A field is one of: document type, document time, patient family, given names,
birth date, sex, MRN, an aligned lab/vital value, that field's unit, that
field's flag, a medication name, that medication's dose, or a condition string.

Observations align on the LOINC canonical name when the bundled dictionary
knows the label, otherwise on a normalized string. A value matches when it is
within ``max(0.02, 1% of the gold value)``. Units match on the UCUM tag when
both sides have one. Empty and missing flags match each other. Medication and
condition names match after case-folding and punctuation stripping.

Provenance boxes are not part of this score. They are checked in unit tests.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from medparse.normalize.loinc import lookup_loinc, norm_key
from medparse.normalize.units import ucum_code
from medparse.parse import parse

_SOURCE_SUFFIXES = (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff")


def run_benchmark(path: str | Path) -> dict[str, Any]:
    root = Path(path)
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    totals: dict[str, dict[str, int]] = {}
    for gold_path in sorted(root.rglob("*.gt.json")):
        source = source_for_gold(gold_path)
        if source is None:
            continue
        gold = json.loads(gold_path.read_text(encoding="utf-8"))
        document = parse(source)
        counts = score_document(document.to_json(), gold)
        suite = source.parent.name
        try:
            source_label = str(source.relative_to(root))
        except ValueError:
            source_label = str(source)
        grouped[suite].append(
            {
                "source": source_label,
                "document_type": document.document_type,
                **counts,
                **_rates(counts["tp"], counts["fp"], counts["fn"]),
            }
        )
    suites = {}
    grand = {"tp": 0, "fp": 0, "fn": 0}
    for suite, rows in grouped.items():
        tp = sum(row["tp"] for row in rows)
        fp = sum(row["fp"] for row in rows)
        fn = sum(row["fn"] for row in rows)
        suites[suite] = {"n_documents": len(rows), **_rates(tp, fp, fn), "tp": tp, "fp": fp, "fn": fn}
        totals[suite] = {"tp": tp, "fp": fp, "fn": fn}
        for key in grand:
            grand[key] += totals[suite][key]
    return {
        "definition": ("Micro-averaged field precision and recall. See medparse.benchmark module docstring."),
        "suites": suites,
        "overall": {**_rates(grand["tp"], grand["fp"], grand["fn"]), **grand},
        "documents": {suite: rows for suite, rows in grouped.items()},
    }


def source_for_gold(gold_path: Path) -> Path | None:
    base = gold_path.name[: -len(".gt.json")]
    for suffix in _SOURCE_SUFFIXES:
        candidate = gold_path.with_name(base + suffix)
        if candidate.is_file():
            return candidate
    return None


def score_document(pred: dict[str, Any], gold: dict[str, Any]) -> dict[str, int]:
    tp = fp = fn = 0

    def scalar(predicted: Any, expected: Any) -> None:
        nonlocal tp, fp, fn
        if _blank(expected) and _blank(predicted):
            return
        if _blank(expected):
            fp += 1
            return
        if _norm_text(predicted) == _norm_text(expected):
            tp += 1
        else:
            fp += 1
            fn += 1

    scalar(pred.get("document_type"), gold.get("document_type"))
    scalar(pred.get("effective"), gold.get("effective"))
    pred_patient = pred.get("patient") or {}
    gold_patient = gold.get("patient") or {}
    scalar(pred_patient.get("family"), gold_patient.get("family"))
    scalar(" ".join(pred_patient.get("given") or []), " ".join(gold_patient.get("given") or []))
    scalar(pred_patient.get("birth_date"), gold_patient.get("birth_date"))
    scalar(pred_patient.get("gender"), gold_patient.get("gender"))
    scalar(pred_patient.get("mrn"), gold_patient.get("mrn"))

    obs_tp, obs_fp, obs_fn = _score_observations(
        pred.get("observations") or [], gold.get("observations") or []
    )
    med_tp, med_fp, med_fn = _score_named(
        pred.get("medications") or [],
        gold.get("medications") or [],
        name_field="name",
        extra="dose",
    )
    cond_tp, cond_fp, cond_fn = _score_conditions(pred.get("conditions") or [], gold.get("conditions") or [])
    tp += obs_tp + med_tp + cond_tp
    fp += obs_fp + med_fp + cond_fp
    fn += obs_fn + med_fn + cond_fn
    return {"tp": tp, "fp": fp, "fn": fn}


def _score_observations(pred: list[dict], gold: list[dict]) -> tuple[int, int, int]:
    pred_groups = _group(pred, _analyte_key)
    gold_groups = _group(gold, _analyte_key)
    tp = fp = fn = 0
    for key in set(pred_groups) | set(gold_groups):
        predicted = pred_groups.get(key, [])
        expected = gold_groups.get(key, [])
        pairs = max(len(predicted), len(expected))
        for index in range(pairs):
            left = predicted[index] if index < len(predicted) else None
            right = expected[index] if index < len(expected) else None
            if left is None:
                fn += 3
                continue
            if right is None:
                fp += 3
                continue
            if _values_close(left.get("value"), right.get("value")):
                tp += 1
            else:
                fp += 1
                fn += 1
            if _units_match(left.get("unit"), right.get("unit")):
                tp += 1
            else:
                fp += 1
                fn += 1
            if _flags_match(left.get("flag"), right.get("flag")):
                tp += 1
            else:
                fp += 1
                fn += 1
    return tp, fp, fn


def _score_named(
    pred: list[dict],
    gold: list[dict],
    *,
    name_field: str,
    extra: str | None,
) -> tuple[int, int, int]:
    pred_groups = _group(pred, lambda item: norm_key(str(item.get(name_field, ""))))
    gold_groups = _group(gold, lambda item: norm_key(str(item.get(name_field, ""))))
    tp = fp = fn = 0
    fields = 2 if extra else 1
    for key in set(pred_groups) | set(gold_groups):
        if not key:
            continue
        predicted = pred_groups.get(key, [])
        expected = gold_groups.get(key, [])
        pairs = max(len(predicted), len(expected))
        for index in range(pairs):
            left = predicted[index] if index < len(predicted) else None
            right = expected[index] if index < len(expected) else None
            if left is None:
                fn += fields
                continue
            if right is None:
                fp += fields
                continue
            tp += 1  # name aligned
            if extra:
                if _values_close(left.get(extra), right.get(extra)):
                    tp += 1
                else:
                    fp += 1
                    fn += 1
    return tp, fp, fn


def _score_conditions(pred: list[dict], gold: list[Any]) -> tuple[int, int, int]:
    pred_keys = [norm_key(item.get("text", "")) for item in pred]
    gold_keys = [norm_key(item if isinstance(item, str) else item.get("text", "")) for item in gold]
    pred_set = {key for key in pred_keys if key}
    gold_set = {key for key in gold_keys if key}
    tp = len(pred_set & gold_set)
    fp = len(pred_set - gold_set)
    fn = len(gold_set - pred_set)
    return tp, fp, fn


def _group(items: list[dict], key_fn) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for item in items:
        grouped[key_fn(item)].append(item)
    return grouped


def _analyte_key(item: dict) -> str:
    mapped = lookup_loinc(str(item.get("name", "")))
    name = mapped["canonical"] if mapped else str(item.get("name", ""))
    return norm_key(name)


def _values_close(pred: Any, gold: Any) -> bool:
    if pred is None or gold is None:
        return pred is None and gold is None
    try:
        left = float(pred)
        right = float(gold)
    except (TypeError, ValueError):
        return str(pred).strip().lower() == str(gold).strip().lower()
    return abs(left - right) <= max(0.02, 0.01 * abs(right))


def _units_match(pred: Any, gold: Any) -> bool:
    if _blank(pred) and _blank(gold):
        return True
    pred_code = ucum_code(None if pred is None else str(pred))
    gold_code = ucum_code(None if gold is None else str(gold))
    if pred_code and gold_code:
        return pred_code == gold_code
    return _norm_text(pred) == _norm_text(gold)


def _flags_match(pred: Any, gold: Any) -> bool:
    return _norm_text(pred or "") == _norm_text(gold or "")


def _blank(value: Any) -> bool:
    return value is None or value == "" or value == []


def _norm_text(value: Any) -> str:
    return norm_key("" if value is None else str(value))


def _rates(tp: int, fp: int, fn: int) -> dict[str, float]:
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }
