from pathlib import Path

import pytest
from typer.testing import CliRunner

from medparse.cli import app
from medparse.errors import ExtractionError
from medparse.extract.rules import RulesExtractor
from medparse.normalize.frequency import frequency_per_day
from medparse.normalize.loinc import lookup_loinc, norm_key, table
from medparse.normalize.units import convert_quantity, infer_flag, to_si, ucum_code
from medparse.parse import parse, parse_text
from medparse.synthetic import _write_pdf
from medparse.types import MedicationRec

LAB = """
Riverside Synthetic Medical Center
SYNTHETIC DOCUMENT - NOT REAL PHI - NOT FOR CLINICAL USE

LABORATORY REPORT

Patient: Doe, Jane Q
DOB: 04/02/1978
MRN: SYN-42
Sex: F
Collected: 2026-02-11 07:40

Results
Hemoglobin        11.2    g/dL              12.0-15.5   L
WBC               6.1     10*3/uL           4.5-11.0
Glucose           180     mg/dL             70-99       H
LDL               118     mg/dL             <100        H

Vitals
BP: 142/88 mmHg
Heart Rate: 76 bpm
"""


@pytest.mark.parametrize(
    ("row", "name", "value", "unit", "comparator"),
    [
        ("Hemoglobin < 5.0 g/dL 12.0-15.5", "Hemoglobin", 5.0, "g/dL", "<"),
        ("Glucose > 20 mg/dL 70-99", "Glucose", 20.0, "mg/dL", ">"),
        ("Glucose >20 mg/dL 70-99", "Glucose", 20.0, "mg/dL", ">"),
        ("Hemoglobin <5.0 g/dL 12.0-15.5", "Hemoglobin", 5.0, "g/dL", "<"),
            ("Hemoglobin <=5.0 g/dL 12.0-15.5", "Hemoglobin", 5.0, "g/dL", "<="),
            ("Glucose >= 20 mg/dL 70-99", "Glucose", 20.0, "mg/dL", ">="),
        ("Hemoglobin 5.0 g/dL 12.0-15.5", "Hemoglobin", 5.0, "g/dL", None),
    ],
)
def test_lab_comparators_are_preserved(
    row: str, name: str, value: float, unit: str, comparator: str | None):
    doc = parse_text(
        f"""
Riverside Synthetic Medical Center
SYNTHETIC DOCUMENT - NOT REAL PHI - NOT FOR CLINICAL USE

LABORATORY REPORT

Patient: Doe, Jane Q
Collected: 2026-02-11 07:40

Results
{row}
"""
    )
    assert len(doc.observations) == 1
    observation = doc.observations[0]
    assert observation.name == name
    assert observation.value == value
    assert observation.unit == unit
    assert observation.comparator == comparator
    bundle = doc.to_fhir()
    resources = [entry["resource"] for entry in bundle["entry"]]
    fhir_observation = next(resource for resource in resources if resource["resourceType"] == "Observation")
    quantity = fhir_observation["valueQuantity"]
    assert quantity["value"] == value
    assert quantity["unit"] == unit
    assert quantity.get("comparator") == comparator


def test_rules_extract_core_fields():
    doc = parse_text(LAB)
    assert doc.document_type == "lab_report"
    assert doc.synthetic_banner is True
    assert doc.patient.family == "Doe"
    assert doc.patient.given == ["Jane", "Q"]
    assert doc.patient.birth_date == "1978-04-02"
    assert doc.patient.gender == "female"
    assert doc.patient.mrn == "SYN-42"
    assert doc.effective == "2026-02-11T07:40:00"
    by_name = {item.name: item for item in doc.observations}
    assert by_name["Hemoglobin"].value == 11.2
    assert by_name["Hemoglobin"].flag == "L"
    assert by_name["Hemoglobin"].loinc == "718-7"
    assert by_name["Leukocytes"].loinc == "6690-2"
    assert by_name["Glucose"].flag == "H"
    assert by_name["Glucose"].value_si == round(180 / 18.0182, 4)
    assert by_name["Cholesterol in LDL"].loinc == "2089-1"
    assert by_name["Systolic blood pressure"].value == 142
    assert by_name["Diastolic blood pressure"].value == 88
    assert by_name["Heart rate"].loinc == "8867-4"
    assert "Hemoglobin" in doc.to_markdown()
    assert "Jane Q Doe" in doc.to_html()


def test_discharge_meds_and_problems():
    text = """
DISCHARGE SUMMARY
SYNTHETIC DOCUMENT - NOT REAL PHI - NOT FOR CLINICAL USE
Patient: Luis Ortega
DOB: 1952-11-19
MRN: SYN-10002
Sex: M
Discharged: 2026-03-08

Problems
- Heart failure

Medications
- Furosemide 40 mg PO daily
- Lisinopril 5 mg PO daily

Hospital course
Admitted for volume overload. Synthetic narrative only.
"""
    doc = parse_text(text)
    assert doc.document_type == "discharge_summary"
    assert [item.text for item in doc.conditions] == ["Heart failure"]
    assert doc.medications[0].name == "Furosemide"
    assert doc.medications[0].rxnorm == "4603"
    assert doc.medications[0].dose == 40
    assert doc.medications[1].rxnorm == "29046"
    assert "volume overload" in doc.note


def test_ocr_repairs_for_spo2_ranges_and_mrn():
    text = """
LABORATORY REPORT
SYNTHETIC DOCUMENT - NOT REAL PHI - NOT FOR CLINICAL USE
Patient: Samir Haddad
DOB: 1983-12-03
MRN: SYN- 10006
Sex: M
Collected: 2025-10-10 08:20
Results
Hemoglobin 15 g/dL 13).5-17.5
Vitals
Sp02: 98 %
"""
    doc = parse_text(text)
    assert doc.patient.mrn == "SYN-10006"
    by_name = {item.name: item for item in doc.observations}
    assert by_name["Hemoglobin"].reference_low == 13.5
    assert by_name["Oxygen saturation"].value == 98
    assert by_name["Oxygen saturation"].loinc == "59408-5"


def test_loinc_fuzzy_and_units():
    assert lookup_loinc("Hemog1obin")["loinc"] == "718-7"
    assert lookup_loinc("WBC")["canonical"] == "Leukocytes"
    assert ucum_code("K/uL") == "10*3/uL"
    assert ucum_code("mmHg") == "mm[Hg]"
    assert infer_flag(11, 12, 15) == "L"
    assert infer_flag(13, 12, 15) == "N"
    celsius = convert_quantity(98.6, "[degF]", "Cel")
    assert abs(celsius - 37.0) < 0.05
    kg = convert_quantity(180, "[lb_av]", "kg")
    assert abs(kg - 81.646) < 0.05
    si = to_si("Creatinine", 1.0, "mg/dL")
    assert si is not None
    assert si[1] == "umol/L"
    assert abs(si[0] - 88.4) < 0.01


@pytest.mark.parametrize(
    ("alias", "code"),
    [
        ("Hgb", "718-7"),
        ("Plt", "777-3"),
        ("BUN", "3094-0"),
        ("Alk Phos", "6768-6"),
        ("T Bili", "1975-2"),
        ("Hb A1c", "4548-4"),
    ],
)
def test_short_chemistry_panel_aliases(alias: str, code: str):
    row = lookup_loinc(alias)
    assert row is not None
    assert row["loinc"] == code


def test_ldl_keeps_the_direct_assay_code():
    assert lookup_loinc("LDL")["loinc"] == "2089-1"
    ldl_codes = set()
    for row in table():
        names = [row["canonical"], *row.get("aliases", [])]
        if any("ldl" in norm_key(name) for name in names):
            ldl_codes.add(row["loinc"])
    assert ldl_codes == {"2089-1"}


def test_date_order_reads_the_same_string_both_ways(tmp_path: Path):
    month_first = parse_text(LAB)
    day_first = parse_text(LAB, date_order="DMY")
    assert month_first.patient.birth_date == "1978-04-02"
    assert day_first.patient.birth_date == "1978-02-04"
    assert month_first.effective == day_first.effective == "2026-02-11T07:40:00"
    extractor = RulesExtractor(date_order="dmy")
    assert extractor.date_order == "DMY"
    pdf = tmp_path / "lab.pdf"
    _write_pdf(pdf, LAB)
    assert parse(pdf).patient.birth_date == "1978-04-02"
    assert parse(pdf, date_order="DMY").patient.birth_date == "1978-02-04"
    with pytest.raises(ExtractionError):
        parse_text(LAB, date_order="YMD")
    result = CliRunner().invoke(app, ["parse", str(pdf), "--date-order", "DMY", "--format", "json"])
    assert result.exit_code == 0, result.stdout
    assert "1978-02-04" in result.stdout
    rejected = CliRunner().invoke(app, ["parse", str(pdf), "--date-order", "YMD"])
    assert rejected.exit_code != 0


def test_frequency_per_day_maps_known_tokens_only():
    text = """
MEDICATION LIST
SYNTHETIC DOCUMENT - NOT REAL PHI - NOT FOR CLINICAL USE
Patient: Helen Cho
DOB: 1944-09-12
MRN: SYN-10005
Sex: F
Date: 2026-04-02

Medications
- Warfarin 5 mg PO daily
- Metoprolol 25 mg PO BID
- Acetaminophen 500 mg PO TID
- Trazodone 50 mg PO QHS
- Morphine 2 mg IV q8h
- Melatonin 3 mg PO weekly
"""
    doc = parse_text(text)
    by_name = {item.name: item for item in doc.medications}
    assert by_name["Warfarin"].frequency == "daily"
    assert by_name["Warfarin"].frequency_per_day == 1.0
    assert by_name["Metoprolol"].frequency == "BID"
    assert by_name["Metoprolol"].frequency_per_day == 2.0
    assert by_name["Acetaminophen"].frequency_per_day == 3.0
    assert by_name["Trazodone"].frequency == "QHS"
    assert by_name["Trazodone"].frequency_per_day == 1.0
    assert by_name["Morphine"].frequency == "q8h"
    assert by_name["Morphine"].frequency_per_day == 3.0
    assert by_name["Melatonin"].frequency == "weekly"
    assert by_name["Melatonin"].frequency_per_day is None
    assert frequency_per_day("  Bid ") == 2.0
    assert frequency_per_day("q12h") is None
    assert frequency_per_day("twice daily") is None
    assert frequency_per_day(None) is None
    assert frequency_per_day("  ") is None
    assert MedicationRec(name="Example", frequency="TID").frequency_per_day == 3.0
