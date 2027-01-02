# SPDX-License-Identifier: Apache-2.0
"""Offline rule extractor.

This is the default. It needs no network and no model weights. It is aimed at
the layouts medparse generates and at similar lab tables, problem lists, and
labeled vital lines. It will miss free-text prose and unusual templates; that
is what the optional LLM extractor is for.
"""

from __future__ import annotations

import re

from medparse.errors import ExtractionError
from medparse.extract.base import Extraction
from medparse.ingest import IngestedPage
from medparse.ocr.cleanup import lines_from_words, repair_line
from medparse.types import (
    ConditionRec,
    MedicationRec,
    ObservationRec,
    PatientInfo,
    Provenance,
)

_PATIENT_RE = re.compile(r"(?i)^patient(?:\s+name)?\s*:\s*(.+)$")
_DOB_RE = re.compile(r"(?i)^(?:dob|date of birth)\s*:\s*(.+)$")
_MRN_RE = re.compile(r"(?i)^(?:mrn|medical record(?:\s+number)?)\s*:\s*([A-Za-z0-9][A-Za-z0-9\-]{2,})")
_SEX_RE = re.compile(r"(?i)^(?:sex|gender)\s*:\s*([A-Za-z]+)")
_WHEN_RE = re.compile(
    r"(?i)^(?:collected|collection date|discharged|discharge date|study date|date)\s*:\s*(.+)$"
)
_FLAG_RE = re.compile(r"(?i)\s+(HH|LL|CRIT|CRITICAL|HIGH|LOW|HI|LO|ABNORMAL|NORMAL|ABN|H|L|A|N)\s*$")
_RANGE_RE = re.compile(r"(?i)\s+((?:<|>)\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*-\s*\d+(?:\.\d+)?)\s*$")
_MED_RE = re.compile(
    r"(?i)^(?P<name>[A-Za-z][A-Za-z][A-Za-z \-]{0,40}?)\s+"
    r"(?P<dose>\d+(?:\.\d+)?)\s*"
    r"(?P<unit>mg|mcg|g|ml|iu|units|%)"
    r"(?:\s+(?P<route>PO|IV|IM|SQ|SC|SL|PR|INH|TOP))?"
    r"(?:\s+(?P<freq>[A-Za-z0-9][A-Za-z0-9 \-]{0,40}))?\s*$"
)
_BULLET_RE = re.compile(r"^(?:[\-\*\u2022]+|\d+[.)])\s+")

_SECTIONS = {
    "problems": "problems",
    "problem list": "problems",
    "diagnoses": "problems",
    "discharge diagnoses": "problems",
    "assessment": "problems",
    "medications": "medications",
    "home medications": "medications",
    "discharge medications": "medications",
    "vitals": "vitals",
    "vital signs": "vitals",
    "results": "labs",
    "laboratory results": "labs",
    "hospital course": "narrative",
    "course": "narrative",
}

_FLAG_MAP = {
    "H": "H",
    "HI": "H",
    "HIGH": "H",
    "L": "L",
    "LO": "L",
    "LOW": "L",
    "HH": "HH",
    "LL": "LL",
    "CRIT": "HH",
    "CRITICAL": "HH",
    "A": "A",
    "ABN": "A",
    "ABNORMAL": "A",
    "N": "N",
    "NORMAL": "N",
}

_VITALS: list[tuple[str, re.Pattern[str], str, str]] = [
    (
        "blood_pressure",
        re.compile(r"(?i)^(?:blood pressure|bp)\s*:\s*(\d{2,3})\s*/\s*(\d{2,3})(?:\s*mmhg)?\s*$"),
        "mmHg",
        "vital-signs",
    ),
    (
        "heart_rate",
        re.compile(r"(?i)^(?:heart rate|pulse|ventricular rate)\s*:\s*(\d{2,3})(?:\s*(?:bpm|/min))?\s*$"),
        "bpm",
        "vital-signs",
    ),
    (
        "temperature",
        re.compile(r"(?i)^(?:body temperature|temperature|temp)\s*:\s*(\d{2,3}(?:\.\d+)?)\s*([FC])?\s*$"),
        "F",
        "vital-signs",
    ),
    (
        "spo2",
        re.compile(r"(?i)^(?:sp[o0]2|oxygen saturation|o2 sat|pulse ox)\s*:\s*(\d{2,3})\s*%?\s*$"),
        "%",
        "vital-signs",
    ),
    (
        "resp_rate",
        re.compile(r"(?i)^(?:respiratory rate|resp rate)\s*:\s*(\d{1,2})(?:\s*/\s*min)?\s*$"),
        "/min",
        "vital-signs",
    ),
    (
        "weight",
        re.compile(r"(?i)^(?:body weight|weight)\s*:\s*(\d+(?:\.\d+)?)\s*(kg|lb|lbs)\s*$"),
        "kg",
        "vital-signs",
    ),
    (
        "height",
        re.compile(r"(?i)^(?:body height|height)\s*:\s*(\d+(?:\.\d+)?)\s*(cm|in)\s*$"),
        "cm",
        "vital-signs",
    ),
    (
        "bmi",
        re.compile(r"(?i)^(?:bmi|body mass index)\s*:\s*(\d+(?:\.\d+)?)\s*$"),
        "kg/m2",
        "vital-signs",
    ),
]


class RulesExtractor:
    name = "rules"

    def __init__(self, date_order: str = "MDY") -> None:
        self.date_order = normalize_date_order(date_order)

    def extract(self, pages: list[IngestedPage]) -> Extraction:
        lines = _iter_lines(pages)
        blob = "\n".join(line["text"] for line in lines)
        patient = _patient_from_lines(lines, date_order=self.date_order)
        effective = _first_datetime(lines, date_order=self.date_order)
        doc_type = _document_type(blob)
        observations: list[ObservationRec] = []
        medications: list[MedicationRec] = []
        conditions: list[ConditionRec] = []
        notes: list[str] = []
        warnings: list[str] = []
        section: str | None = None

        for line in lines:
            switched = _section_name(line["text"])
            if switched:
                section = switched
                continue
            vital = _parse_vital(line)
            if vital:
                observations.extend(vital)
                continue
            lab = _parse_lab(line)
            if lab is not None:
                observations.append(lab)
                continue
            if section == "narrative":
                if line["text"].strip():
                    notes.append(line["text"].strip())
                continue
            if section == "problems":
                text = _BULLET_RE.sub("", line["text"]).strip()
                if text and not _section_name(text):
                    conditions.append(
                        ConditionRec(
                            text=text,
                            confidence=0.7,
                            provenance=_prov(line),
                        )
                    )
                continue
            med = _parse_med(line)
            if med is not None and (section == "medications" or med.route or med.frequency):
                medications.append(med)
            elif section == "medications" and line["text"].strip():
                warnings.append(f"Unparsed medication line: {line['text'][:80]}")

        if not observations and not medications and not conditions:
            warnings.append("No structured clinical fields were found.")
        return Extraction(
            document_type=doc_type,
            effective=effective,
            patient=patient,
            observations=observations,
            medications=medications,
            conditions=conditions,
            note=" ".join(notes).strip(),
            warnings=warnings,
            extractor=self.name,
        )


def _iter_lines(pages: list[IngestedPage]) -> list[dict]:
    lines: list[dict] = []
    for page in pages:
        if page.words:
            lines.extend(lines_from_words(page.words, page=page.page))
            continue
        for raw in page.text.splitlines():
            text = repair_line(raw)
            if text:
                lines.append({"text": text, "page": page.page, "bbox": None, "confidence": None})
    return lines


def _prov(line: dict) -> Provenance:
    confidence = line.get("confidence")
    return Provenance(
        page=int(line["page"]),
        bbox=line.get("bbox"),
        snippet=line["text"][:240],
        confidence=confidence,
    )


def _confidence(line: dict, base: float) -> float:
    word = line.get("confidence")
    if word is None:
        return round(base, 2)
    adjusted = base * (0.55 + 0.45 * float(word))
    return round(max(0.05, min(adjusted, 0.99)), 2)


def _document_type(text: str) -> str:
    head = text[:1800].upper()
    if "DISCHARGE SUMMARY" in head:
        return "discharge_summary"
    if "MEDICATION LIST" in head:
        return "medication_list"
    if "ELECTROCARDIOGRAM" in head or "ECG PRINTOUT" in head or "ECG STRIP" in head:
        return "ecg_printout"
    if "LABORATORY REPORT" in head or "LAB REPORT" in head:
        return "lab_report"
    return "unknown"


def _section_name(line: str) -> str | None:
    key = re.sub(r"[^a-z0-9]+", " ", line.lower()).strip()
    return _SECTIONS.get(key)


def normalize_date_order(value: str) -> str:
    """Return ``MDY`` or ``DMY``. The default reading of ``04/02/1978`` is MDY."""

    key = (value or "").strip().upper()
    if key not in {"MDY", "DMY"}:
        raise ExtractionError(f"date_order must be MDY or DMY, got {value!r}.")
    return key


def _patient_from_lines(lines: list[dict], date_order: str = "MDY") -> PatientInfo:
    family = ""
    given: list[str] = []
    birth = None
    gender = "unknown"
    mrn = ""
    for line in lines:
        text = line["text"]
        matched = _PATIENT_RE.match(text)
        if matched and not family and not given:
            family, given = _split_name(matched.group(1))
            continue
        matched = _DOB_RE.match(text)
        if matched and birth is None:
            birth = _parse_datetime(matched.group(1), date_order=date_order)
            if birth and "T" in birth:
                birth = birth.split("T", 1)[0]
            continue
        matched = _MRN_RE.match(text)
        if matched and not mrn:
            mrn = matched.group(1)
            continue
        matched = _SEX_RE.match(text)
        if matched and gender == "unknown":
            gender = _gender(matched.group(1))
    score = 0.0
    if family or given:
        score += 0.4
    if mrn:
        score += 0.3
    if birth:
        score += 0.2
    if gender != "unknown":
        score += 0.1
    return PatientInfo(
        family=family,
        given=given,
        birth_date=birth,
        gender=gender,  # type: ignore[arg-type]
        mrn=mrn,
        confidence=round(score, 2),
    )


def _split_name(raw: str) -> tuple[str, list[str]]:
    cleaned = re.sub(r"\s+", " ", raw).strip(" .")
    if not cleaned:
        return "", []
    if "," in cleaned:
        family, rest = cleaned.split(",", 1)
        given = [part for part in rest.strip().split(" ") if part]
        return family.strip(), given
    parts = cleaned.split(" ")
    if len(parts) == 1:
        return parts[0], []
    return parts[-1], parts[:-1]


def _gender(raw: str) -> str:
    key = raw.strip().lower().rstrip(".")
    return {
        "m": "male",
        "male": "male",
        "f": "female",
        "female": "female",
        "other": "other",
        "unknown": "unknown",
    }.get(key, "unknown")


def _parse_datetime(value: str, date_order: str = "MDY") -> str | None:
    """Parse an ISO date or a numeric ``MM/DD/YYYY`` / ``DD/MM/YYYY`` date.

    ``date_order`` chooses the numeric reading. ``MDY`` (the default) reads
    ``04/02/1978`` as 2 April 1978. ``DMY`` reads that same string as 4 February
    1978. ISO dates are not reordered. An impossible month or day is left unread
    rather than swapped into the other order.
    """

    order = normalize_date_order(date_order)
    matched = re.search(r"(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?", value.strip())
    if matched:
        date = f"{matched.group(1)}-{matched.group(2)}-{matched.group(3)}"
        if matched.group(4):
            return f"{date}T{matched.group(4)}:{matched.group(5)}:00"
        return date
    matched = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", value)
    if matched:
        first, second, year = int(matched.group(1)), int(matched.group(2)), int(matched.group(3))
        if order == "DMY":
            day, month = first, second
        else:
            month, day = first, second
        if 1 <= month <= 12 and 1 <= day <= 31:
            return f"{year:04d}-{month:02d}-{day:02d}"
    return None


def _first_datetime(lines: list[dict], date_order: str = "MDY") -> str | None:
    for line in lines:
        matched = _WHEN_RE.match(line["text"])
        if matched:
            parsed = _parse_datetime(matched.group(1), date_order=date_order)
            if parsed:
                return parsed
    return None


def _parse_range(raw: str) -> tuple[float | None, float | None]:
    text = raw.replace(" ", "")
    between = re.match(r"^(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)$", text)
    if between:
        return float(between.group(1)), float(between.group(2))
    high = re.match(r"^<(\d+(?:\.\d+)?)$", text)
    if high:
        return None, float(high.group(1))
    low = re.match(r"^>(\d+(?:\.\d+)?)$", text)
    if low:
        return float(low.group(1)), None
    return None, None


def _parse_lab(line: dict) -> ObservationRec | None:
    text = line["text"].strip()
    if ":" in text.split()[0]:
        return None
    flag = ""
    flag_match = _FLAG_RE.search(text)
    if flag_match:
        flag = _FLAG_MAP.get(flag_match.group(1).upper(), "")
        text = text[: flag_match.start()].rstrip()
    range_match = _RANGE_RE.search(text)
    if not range_match:
        return None
    low, high = _parse_range(range_match.group(1))
    if low is None and high is None:
        return None
    body = text[: range_match.start()].rstrip()
    tokens = body.split()
    if len(tokens) < 3:
        return None
    unit = tokens[-1]
    raw_value = tokens[-2]
    name_tokens = tokens[:-2]
    comparator = None
    if name_tokens and name_tokens[-1] in {"<", ">", "<=", ">="}:
        comparator = name_tokens.pop()
    name = " ".join(name_tokens).strip()
    if not re.match(r"^[A-Za-z]", name):
        return None
        value_match = re.match(r"^(<=|>=|<|>)?(\d+(?:\.\d+)?)$", raw_value)
     if not value_match:
        return None
    if not re.match(r"^[A-Za-z0-9{%µμ\[].*", unit):
        return None
     if value_match.group(1):
         comparator = value_match.group(1)
         raw_value = value_match.group(2)
     return ObservationRec(
        name=name,
        value=float(raw_value),
        comparator=comparator,
        unit=unit,
        reference_low=low,
        reference_high=high,
        flag=flag,  # type: ignore[arg-type]
        category="laboratory",
        confidence=_confidence(line, 0.9 if low is not None or high is not None else 0.75),
        provenance=_prov(line),
    )


def _parse_vital(line: dict) -> list[ObservationRec] | None:
    text = line["text"].strip()
    for kind, pattern, default_unit, _category in _VITALS:
        matched = pattern.match(text)
        if not matched:
            continue
        if kind == "blood_pressure":
            systolic = float(matched.group(1))
            diastolic = float(matched.group(2))
            return [
                _vital(line, "Systolic blood pressure", systolic, "mmHg"),
                _vital(line, "Diastolic blood pressure", diastolic, "mmHg"),
            ]
        value = float(matched.group(1))
        unit = default_unit
        if kind == "temperature" and matched.group(2):
            unit = matched.group(2).upper()
        if kind == "weight":
            unit = matched.group(2).lower()
        if kind == "height":
            unit = matched.group(2).lower()
        names = {
            "heart_rate": "Heart rate",
            "temperature": "Body temperature",
            "spo2": "Oxygen saturation",
            "resp_rate": "Respiratory rate",
            "weight": "Body weight",
            "height": "Body height",
            "bmi": "Body mass index",
        }
        return [_vital(line, names[kind], value, unit)]
    return None


def _vital(line: dict, name: str, value: float, unit: str) -> ObservationRec:
    return ObservationRec(
        name=name,
        value=value,
        unit=unit,
        category="vital-signs",
        confidence=_confidence(line, 0.86),
        provenance=_prov(line),
    )


def _parse_med(line: dict) -> MedicationRec | None:
    text = _BULLET_RE.sub("", line["text"]).strip()
    matched = _MED_RE.match(text)
    if not matched:
        return None
    name = re.sub(r"\s+", " ", matched.group("name")).strip()
    if len(name) < 3:
        return None
    freq = (matched.group("freq") or "").strip() or None
    route = (matched.group("route") or "").upper() or None
    if route is None and freq is None:
        return None
    return MedicationRec(
        name=name,
        dose=float(matched.group("dose")),
        dose_unit=matched.group("unit"),
        route=route,
        frequency=freq,
        confidence=_confidence(line, 0.8),
        provenance=_prov(line),
    )
