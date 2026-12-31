# SPDX-License-Identifier: Apache-2.0
"""Apply dictionaries and unit tags to a parsed document."""

from __future__ import annotations

import json
from functools import lru_cache
from importlib.resources import files

from medparse.normalize.loinc import lookup_loinc, norm_key
from medparse.normalize.units import infer_flag, to_si, ucum_code
from medparse.types import MedicationRec, ObservationRec, ParsedDocument


@lru_cache(maxsize=1)
def rxnorm_table() -> dict[str, str]:
    raw = files("medparse").joinpath("data/rxnorm.json").read_text(encoding="utf-8")
    return json.loads(raw)


# The bundled dictionary rows for glucose and creatinine are the
# mass-concentration LOINC terms. When the printed unit is molar, the
# matching moles/volume term for serum or plasma applies instead; the
# reported value and unit are left exactly as printed.
_MOLAR_LOINC: dict[tuple[str, str], tuple[str, str]] = {
    ("Glucose", "mmol/L"): ("14749-6", "Glucose [Moles/volume] in Serum or Plasma"),
    ("Creatinine", "umol/L"): ("14682-9", "Creatinine [Moles/volume] in Serum or Plasma"),
}


def normalize_observation(obs: ObservationRec) -> ObservationRec:
    mapped = lookup_loinc(obs.name)
    name = obs.name
    loinc = obs.loinc
    display = obs.loinc_display
    if mapped:
        name = mapped["canonical"]
        loinc = mapped["loinc"]
        display = mapped["display"]
    ucum = ucum_code(obs.unit)
    molar = _MOLAR_LOINC.get((name, ucum or ""))
    if molar is not None:
        loinc, display = molar
    si = to_si(name, obs.value, obs.unit)
    flag = obs.flag or infer_flag(obs.value, obs.reference_low, obs.reference_high)
    update: dict = {
        "name": name,
        "loinc": loinc,
        "loinc_display": display,
        "ucum": ucum,
        "flag": flag,
    }
    if si is not None:
        update["value_si"] = si[0]
        update["unit_si"] = si[1]
    return obs.model_copy(update=update)


def normalize_medication(med: MedicationRec) -> MedicationRec:
    code = rxnorm_table().get(norm_key(med.name))
    if code and not med.rxnorm:
        return med.model_copy(update={"rxnorm": code})
    return med


def normalize_document(doc: ParsedDocument) -> ParsedDocument:
    observations = _dedupe_obs([normalize_observation(item) for item in doc.observations])
    medications = _dedupe_meds([normalize_medication(item) for item in doc.medications])
    conditions = _dedupe_conditions(doc.conditions)
    warnings = list(doc.warnings)
    for obs in observations:
        if obs.loinc is None and obs.category == "laboratory":
            warnings.append(f"No LOINC match for analyte {obs.name!r}.")
    return doc.model_copy(
        update={
            "observations": observations,
            "medications": medications,
            "conditions": conditions,
            "warnings": warnings,
        }
    )


def _dedupe_obs(items: list[ObservationRec]) -> list[ObservationRec]:
    seen: set[tuple] = set()
    kept: list[ObservationRec] = []
    for item in items:
        key = (norm_key(item.name), item.value, item.unit, item.provenance.page)
        if key in seen:
            continue
        seen.add(key)
        kept.append(item)
    return kept


def _dedupe_meds(items: list[MedicationRec]) -> list[MedicationRec]:
    seen: set[tuple] = set()
    kept: list[MedicationRec] = []
    for item in items:
        key = (norm_key(item.name), item.dose, item.route, item.frequency)
        if key in seen:
            continue
        seen.add(key)
        kept.append(item)
    return kept


def _dedupe_conditions(items):
    seen: set[str] = set()
    kept = []
    for item in items:
        key = norm_key(item.text)
        if not key or key in seen:
            continue
        seen.add(key)
        kept.append(item)
    return kept
