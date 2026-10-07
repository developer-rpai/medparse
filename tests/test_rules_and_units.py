from medparse.normalize.loinc import lookup_loinc
from medparse.normalize.units import convert_quantity, infer_flag, to_si, ucum_code
from medparse.parse import parse_text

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
