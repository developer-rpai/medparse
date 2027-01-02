# SPDX-License-Identifier: Apache-2.0
"""Synthetic NHS-style layout adapter tests. No real patient data."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from medparse.normalize.loinc import lookup_loinc
from medparse.normalize.units import ucum_code
from medparse.parse import parse_text


def _load_adapter() -> ModuleType:
    path = Path(__file__).resolve().parents[1] / "templates" / "nhs_lab_adapter.py"
    spec = importlib.util.spec_from_file_location("nhs_lab_adapter", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


adapter = _load_adapter()


def test_nhs_fixture_parses_with_printed_values_and_units() -> None:
    doc = adapter.parse_nhs(adapter.SAMPLE_REPORT)
    assert doc.document_type == "lab_report"
    assert doc.synthetic_banner is True
    by_name = {item.name: item for item in doc.observations}
    assert set(by_name) == {"Hemoglobin", "Glucose", "Creatinine"}

    haemoglobin = by_name["Hemoglobin"]
    assert haemoglobin.value == 121
    assert haemoglobin.unit == "g/L"
    assert haemoglobin.ucum == "g/L"
    assert haemoglobin.loinc == "718-7"
    assert (haemoglobin.reference_low, haemoglobin.reference_high) == (115, 165)

    glucose = by_name["Glucose"]
    assert glucose.value == 5.2
    assert glucose.unit == "mmol/L"
    assert glucose.ucum == "mmol/L"
    # Molar unit, so the moles/volume term, not the mass-concentration 2345-7.
    assert glucose.loinc == "14749-6"
    assert glucose.loinc_display == "Glucose [Moles/volume] in Serum or Plasma"

    creatinine = by_name["Creatinine"]
    # Printed value and unit stay exactly as reported; umol/L is only the
    # UCUM code tagged alongside.
    assert creatinine.value == 80
    assert creatinine.unit == "µmol/L"
    assert creatinine.ucum == "umol/L"
    assert creatinine.loinc == "14682-9"
    assert creatinine.loinc_display == "Creatinine [Moles/volume] in Serum or Plasma"
    assert (creatinine.reference_low, creatinine.reference_high) == (60, 110)


def test_nhs_provenance_keeps_the_original_printed_row() -> None:
    doc = adapter.parse_nhs(adapter.SAMPLE_REPORT)
    snippets = {item.name: item.provenance.snippet for item in doc.observations}
    assert snippets["Hemoglobin"] == "Haemoglobin: 121 g/L [115-165]"
    assert snippets["Glucose"] == "Glucose: 5.2 mmol/L [3.9-5.5]"
    assert snippets["Creatinine"] == "Creatinine: 80 µmol/L [60-110]"


    @pytest.mark.parametrize(
        ("row", "comparator", "value"),
        [
            ("Haemoglobin: <5.0 g/L [115-165]", "<", 5.0),
            ("Haemoglobin: < 5.0 g/L [115-165]", "<", 5.0),
            ("Haemoglobin: <=5.0 g/L [115-165]", "<=", 5.0),
            ("Glucose: >20 mmol/L [3.9-5.5]", ">", 20.0),
            ("Glucose: >= 20 mmol/L [3.9-5.5]", ">=", 20.0),
            ("Haemoglobin: 121 g/L [115-165]", None, 121.0),
        ],
    )
    def test_nhs_censored_values_keep_their_comparator(
        row: str, comparator: str | None, value: float
    ) -> None:
        doc = adapter.parse_nhs(
            f"""\
    SYNTHETIC DOCUMENT - NOT REAL PHI - NOT FOR CLINICAL USE

    LABORATORY REPORT

    Patient: Sample Person
    Collected: 04/03/2026

    Results
    {row}
    """
        )
        assert len(doc.observations) == 1
        observation = doc.observations[0]
        # "<5.0" is a censored result, not an exact 5.0: the comparator is
        # part of the reported value and must survive the adapter rewrite.
        assert observation.value == value
        assert observation.comparator == comparator
        assert observation.provenance.snippet == row
        bundle = doc.to_fhir()
        fhir_observation = next(
            entry["resource"]
            for entry in bundle["entry"]
            if entry["resource"]["resourceType"] == "Observation"
        )
        quantity = fhir_observation["valueQuantity"]
        assert quantity["value"] == value
        assert quantity.get("comparator") == comparator


def test_nhs_dates_are_day_first() -> None:
    doc = adapter.parse_nhs(adapter.SAMPLE_REPORT)
    assert doc.patient.birth_date == "1985-09-23"
    # 04/03/2026 read day-first is 4 March, not 3 April.
    assert doc.effective == "2026-03-04"
    assert all(item.effective == "2026-03-04" for item in doc.observations)


def test_haemoglobin_alias_and_si_ucum_codes() -> None:
    row = lookup_loinc("Haemoglobin")
    assert row is not None
    assert row["canonical"] == "Hemoglobin"
    assert row["loinc"] == "718-7"
    assert ucum_code("g/L") == "g/L"
    assert ucum_code("µmol/L") == "umol/L"
    assert ucum_code("umol/L") == "umol/L"


def test_mass_units_keep_the_mass_concentration_loinc() -> None:
    doc = parse_text(
        """
SYNTHETIC DOCUMENT - NOT REAL PHI - NOT FOR CLINICAL USE

LABORATORY REPORT

Patient: Sample Person
Collected: 2026-03-04

Results
Glucose   94   mg/dL   70-99
Creatinine   0.9   mg/dL   0.6-1.2
"""
    )
    by_name = {item.name: item for item in doc.observations}
    assert by_name["Glucose"].loinc == "2345-7"
    assert by_name["Creatinine"].loinc == "2160-0"


def test_nhs_fhir_quantity_keeps_printed_unit_with_ucum_code() -> None:
    doc = adapter.parse_nhs(adapter.SAMPLE_REPORT)
    bundle = doc.to_fhir()
    observations = [
        entry["resource"] for entry in bundle["entry"] if entry["resource"]["resourceType"] == "Observation"
    ]
    creatinine = next(
        item for item in observations if item["code"]["coding"][0]["code"] == "14682-9"
    )
    quantity = creatinine["valueQuantity"]
    assert quantity["value"] == 80
    assert quantity["unit"] == "µmol/L"
    assert quantity["system"] == "http://unitsofmeasure.org"
    assert quantity["code"] == "umol/L"
