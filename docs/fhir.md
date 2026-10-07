# FHIR and flat JSON

## Validation

`fhir.resources` 7 and later ship R4B, HL7's technical correction of R4, and do not ship a separate R4 module. medparse builds R4 resources and validates them with the R4B models:

- `Bundle` type `collection`
- `Patient`
- `Observation` for labs (`laboratory`) and vitals (`vital-signs`)
- `Condition`
- `MedicationStatement`
- `DiagnosticReport`
- `DocumentReference`
- `Provenance`

Document types use LOINC: laboratory report `11502-2`, discharge summary `18842-5`, medication list `10160-0`, ECG `11524-6`.

## Provenance

Each extracted field can carry a page number, a bounding box in pixels, a snippet, and a confidence. The bundle copies that onto the extension `urn:medparse:fhir:source-provenance`. `DocumentReference.attachment.hash` is the SHA-1 of the file bytes, which is what FHIR asks for. The flat record's `sha256` is the SHA-256 of the same bytes.

## Units

The Observation value is the number printed on the page, in the printed unit, with a UCUM code when the small map knows it. A note on the Observation mentions the SI companion when `to_si` has a factor (glucose mg/dL to mmol/L by 18.0182, creatinine mg/dL to µmol/L by 88.4, and a few others). The reported value is not replaced.

## Codes that are easy to misread

| Printed name | Code | Why this one |
| --- | --- | --- |
| LDL | 2089-1 | Direct assay. Calculated LDL is 13457-7 and is not selected from the bare word. |
| eGFR | 98979-8 | CKD-EPI 2021 creatinine equation. |
| Glucose | 2345-7 | Mass concentration in serum or plasma. |
| Hemoglobin A1c | 4548-4 | |
| Oxygen saturation | 59408-5 | Pulse oximetry. The rules also accept the OCR form `Sp02`. |

RxNorm codes in `data/rxnorm.json` are ingredient-level (metformin 6809, lisinopril 29046, furosemide 4603, and a few more). They are not clinical drugs.

## Flat record

`to_json()` is the Pydantic dump: `document_type`, `effective`, `patient`, `observations`, `medications`, `conditions`, `note`, `pages`, `warnings`, `meta`. People who do not want FHIR can stop there. Analytics reads either parsed documents or these JSON files, and it skips `*.gt.json`.
