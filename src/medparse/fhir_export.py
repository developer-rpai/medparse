# SPDX-License-Identifier: Apache-2.0
"""Build a validated FHIR Bundle.

``fhir.resources`` 7+ ships R4B rather than a separate R4 package. R4B is HL7's
technical correction of R4. The resources below use R4 elements (Patient,
Observation, Condition, MedicationStatement, DiagnosticReport, DocumentReference,
Provenance) and are validated with the R4B models.
"""

from __future__ import annotations

import base64
import hashlib
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from medparse._version import __version__
from medparse.types import ParsedDocument

_PROVENANCE_URL = "urn:medparse:fhir:source-provenance"
_DOC_CODES = {
    "lab_report": ("11502-2", "Laboratory report"),
    "discharge_summary": ("18842-5", "Discharge summary"),
    "medication_list": ("10160-0", "History of Medication use Narrative"),
    "ecg_printout": ("11524-6", "EKG study"),
    "unknown": (None, "Clinical document"),
}
_INTERPRETATION = {
    "H": "High",
    "L": "Low",
    "HH": "Critical high",
    "LL": "Critical low",
    "A": "Abnormal",
    "N": "Normal",
}


def to_fhir(doc: ParsedDocument) -> dict[str, Any]:
    from fhir.resources.R4B.bundle import Bundle

    payload = _drop_none(_bundle_dict(doc))
    model = Bundle.model_validate(payload)
    dumped = model.model_dump(mode="json", by_alias=True, exclude_none=True)
    if "resourceType" not in dumped:
        dumped["resourceType"] = "Bundle"
    return dumped


def _bundle_dict(doc: ParsedDocument) -> dict[str, Any]:
    patient_id = str(uuid4())
    doc_id = str(uuid4())
    report_id = str(uuid4())
    patient_ref = f"urn:uuid:{patient_id}"
    doc_ref = f"urn:uuid:{doc_id}"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entries: list[dict[str, Any]] = [
        _entry(patient_id, _patient(doc, patient_id)),
        _entry(doc_id, _document_reference(doc, doc_id, patient_ref, now)),
    ]
    result_refs: list[dict[str, str]] = []
    obs_full_urls: list[str] = []
    for obs in doc.observations:
        oid = str(uuid4())
        full = f"urn:uuid:{oid}"
        entries.append(_entry(oid, _observation(doc, obs, oid, patient_ref)))
        result_refs.append({"reference": full})
        obs_full_urls.append(full)
    for condition in doc.conditions:
        cid = str(uuid4())
        entries.append(_entry(cid, _condition(doc, condition, cid, patient_ref)))
    for med in doc.medications:
        mid = str(uuid4())
        entries.append(_entry(mid, _medication(doc, med, mid, patient_ref)))
    entries.append(_entry(report_id, _diagnostic_report(doc, report_id, patient_ref, result_refs)))
    targets = [{"reference": item} for item in obs_full_urls] or [{"reference": doc_ref}]
    prov_id = str(uuid4())
    entries.append(_entry(prov_id, _provenance(doc, prov_id, targets, doc_ref, now)))
    bundle: dict[str, Any] = {
        "resourceType": "Bundle",
        "type": "collection",
        "timestamp": now,
        "identifier": {
            "system": "urn:medparse:document",
            "value": doc.document_id,
        },
        "entry": entries,
    }
    if doc.synthetic_banner:
        bundle["meta"] = {"security": [_htest()]}
    return bundle


def _entry(resource_id: str, resource: dict[str, Any]) -> dict[str, Any]:
    return {"fullUrl": f"urn:uuid:{resource_id}", "resource": resource}


def _htest() -> dict[str, str]:
    return {
        "system": "http://terminology.hl7.org/CodeSystem/v3-ActReason",
        "code": "HTEST",
        "display": "test health data",
    }


def _meta(doc: ParsedDocument) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "tag": [
            {
                "system": "urn:medparse:meta",
                "code": "extracted",
                "display": f"Extracted by medparse {__version__}",
            }
        ]
    }
    if doc.synthetic_banner:
        meta["security"] = [_htest()]
    return meta


def _source_extension(prov) -> dict[str, Any] | None:
    if prov is None:
        return None
    parts: list[dict[str, Any]] = [{"url": "page", "valueInteger": int(prov.page)}]
    if prov.bbox is not None:
        parts.extend(
            [
                {"url": "x", "valueDecimal": round(prov.bbox.x, 2)},
                {"url": "y", "valueDecimal": round(prov.bbox.y, 2)},
                {"url": "width", "valueDecimal": round(prov.bbox.width, 2)},
                {"url": "height", "valueDecimal": round(prov.bbox.height, 2)},
            ]
        )
    if prov.snippet:
        parts.append({"url": "snippet", "valueString": prov.snippet[:500]})
    if prov.confidence is not None:
        parts.append({"url": "confidence", "valueDecimal": round(float(prov.confidence), 3)})
    return {"url": _PROVENANCE_URL, "extension": parts}


def _with_extension(resource: dict[str, Any], prov) -> dict[str, Any]:
    extension = _source_extension(prov)
    if extension:
        resource["extension"] = [extension]
    return resource


def _patient(doc: ParsedDocument, resource_id: str) -> dict[str, Any]:
    patient = doc.patient
    resource: dict[str, Any] = {
        "resourceType": "Patient",
        "id": resource_id,
        "meta": _meta(doc),
        "gender": patient.gender,
    }
    if patient.family or patient.given:
        resource["name"] = [
            {
                "use": "official",
                "family": patient.family or None,
                "given": patient.given or None,
                "text": patient.display_name,
            }
        ]
    if patient.birth_date:
        resource["birthDate"] = patient.birth_date
    if patient.mrn:
        resource["identifier"] = [
            {
                "system": "urn:medparse:mrn",
                "value": patient.mrn,
                "type": {
                    "coding": [
                        {
                            "system": "http://terminology.hl7.org/CodeSystem/v2-0203",
                            "code": "MR",
                            "display": "Medical record number",
                        }
                    ]
                },
            }
        ]
    return resource


def _observation(doc: ParsedDocument, obs, resource_id: str, patient_ref: str) -> dict[str, Any]:
    coding: list[dict[str, str]] = []
    if obs.loinc:
        coding.append(
            {
                "system": "http://loinc.org",
                "code": obs.loinc,
                "display": obs.loinc_display or obs.name,
            }
        )
    resource: dict[str, Any] = {
        "resourceType": "Observation",
        "id": resource_id,
        "meta": _meta(doc),
        "status": "final",
        "category": [
            {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/observation-category",
                        "code": obs.category,
                    }
                ]
            }
        ],
        "code": {"coding": coding or None, "text": obs.name},
        "subject": {"reference": patient_ref},
    }
    when = _fhir_datetime(obs.effective or doc.effective)
    if when:
        # FHIR dateTime accepts a date-only value, so keep the original precision.
        # "effectiveDate" is not a valid Observation element.
        resource["effectiveDateTime"] = when
    if obs.value is not None:
        quantity: dict[str, Any] = {"value": obs.value, "unit": obs.unit or obs.ucum}
        if obs.comparator:
            quantity["comparator"] = obs.comparator
        if obs.ucum:
            quantity["system"] = "http://unitsofmeasure.org"
            quantity["code"] = obs.ucum
        resource["valueQuantity"] = quantity
    low = _quantity(obs.reference_low, obs.unit, obs.ucum)
    high = _quantity(obs.reference_high, obs.unit, obs.ucum)
    if low or high:
        resource["referenceRange"] = [{"low": low, "high": high}]
    if obs.flag in _INTERPRETATION:
        resource["interpretation"] = [
            {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation",
                        "code": obs.flag,
                        "display": _INTERPRETATION[obs.flag],
                    }
                ]
            }
        ]
    if obs.value_si is not None and obs.unit_si:
        resource["note"] = [{"text": f"SI equivalent computed by medparse: {obs.value_si} {obs.unit_si}"}]
    return _with_extension(resource, obs.provenance)


def _quantity(value: float | None, unit: str | None, ucum: str | None) -> dict[str, Any] | None:
    if value is None:
        return None
    quantity: dict[str, Any] = {"value": value}
    if unit:
        quantity["unit"] = unit
    if ucum:
        quantity["system"] = "http://unitsofmeasure.org"
        quantity["code"] = ucum
    return quantity


def _condition(doc: ParsedDocument, condition, resource_id: str, patient_ref: str) -> dict[str, Any]:
    resource: dict[str, Any] = {
        "resourceType": "Condition",
        "id": resource_id,
        "meta": _meta(doc),
        "clinicalStatus": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/condition-clinical",
                    "code": "active",
                }
            ]
        },
        "code": {"text": condition.text},
        "subject": {"reference": patient_ref},
    }
    if condition.onset:
        resource["onsetDateTime"] = _fhir_datetime(condition.onset)
    return _with_extension(resource, condition.provenance)


def _medication(doc: ParsedDocument, med, resource_id: str, patient_ref: str) -> dict[str, Any]:
    coding = []
    if med.rxnorm:
        coding.append(
            {
                "system": "http://www.nlm.nih.gov/research/umls/rxnorm",
                "code": med.rxnorm,
                "display": med.name,
            }
        )
    dose_text = " ".join(
        part
        for part in [
            _num(med.dose) if med.dose is not None else "",
            med.dose_unit or "",
            med.route or "",
            med.frequency or "",
        ]
        if part
    )
    resource: dict[str, Any] = {
        "resourceType": "MedicationStatement",
        "id": resource_id,
        "meta": _meta(doc),
        "status": "active",
        "medicationCodeableConcept": {"coding": coding or None, "text": med.name},
        "subject": {"reference": patient_ref},
    }
    if dose_text:
        resource["dosage"] = [{"text": dose_text}]
    return _with_extension(resource, med.provenance)


def _diagnostic_report(
    doc: ParsedDocument,
    resource_id: str,
    patient_ref: str,
    results: list[dict[str, str]],
) -> dict[str, Any]:
    code, display = _DOC_CODES.get(doc.document_type, _DOC_CODES["unknown"])
    coding = []
    if code:
        coding.append({"system": "http://loinc.org", "code": code, "display": display})
    resource: dict[str, Any] = {
        "resourceType": "DiagnosticReport",
        "id": resource_id,
        "meta": _meta(doc),
        "status": "final",
        "code": {"coding": coding or None, "text": display},
        "subject": {"reference": patient_ref},
    }
    when = _fhir_datetime(doc.effective)
    if when:
        if "T" in when:
            resource["effectiveDateTime"] = when
        else:
            resource["effectiveDateTime"] = when + "T00:00:00Z"
    if results:
        resource["result"] = results
    return resource


def _document_reference(
    doc: ParsedDocument,
    resource_id: str,
    patient_ref: str,
    now: str,
) -> dict[str, Any]:
    code, display = _DOC_CODES.get(doc.document_type, _DOC_CODES["unknown"])
    type_coding = []
    if code:
        type_coding.append({"system": "http://loinc.org", "code": code, "display": display})
    attachment: dict[str, Any] = {
        "contentType": doc.media_type or "application/octet-stream",
        "title": doc.source_path.split("/")[-1] or doc.document_id,
    }
    if doc.source_path and doc.source_path not in {"inline", "inline.txt"}:
        attachment["url"] = "file://" + doc.source_path
    if doc.sha256:
        # Attachment.hash is the SHA-1 of the file bytes, per the FHIR spec.
        # The SHA-256 of the same bytes is on the bundle identifier path via description.
        try:
            from pathlib import Path

            data = Path(doc.source_path).read_bytes()
            attachment["hash"] = base64.b64encode(hashlib.sha1(data).digest()).decode()
            attachment["size"] = len(data)
        except OSError:
            attachment["size"] = doc.byte_size or None
    resource: dict[str, Any] = {
        "resourceType": "DocumentReference",
        "id": resource_id,
        "meta": _meta(doc),
        "status": "current",
        "type": {"coding": type_coding or None, "text": display},
        "subject": {"reference": patient_ref},
        "date": now,
        "description": (
            f"Source captured by medparse {__version__}. "
            f"extractor={doc.extractor}; sha256={doc.sha256 or 'unavailable'}."
        ),
        "content": [{"attachment": attachment}],
    }
    return resource


def _provenance(
    doc: ParsedDocument,
    resource_id: str,
    targets: list[dict[str, str]],
    doc_ref: str,
    now: str,
) -> dict[str, Any]:
    return {
        "resourceType": "Provenance",
        "id": resource_id,
        "meta": _meta(doc),
        "target": targets,
        "recorded": now,
        "activity": {
            "coding": [
                {
                    "system": "urn:medparse:activity",
                    "code": "extract",
                    "display": f"medparse {doc.extractor} extractor",
                }
            ]
        },
        "agent": [
            {
                "type": {
                    "coding": [
                        {
                            "system": "http://terminology.hl7.org/CodeSystem/provenance-participant-type",
                            "code": "assembler",
                            "display": "Assembler",
                        }
                    ]
                },
                "who": {"display": f"medparse {__version__}"},
            }
        ],
        "entity": [{"role": "source", "what": {"reference": doc_ref}}],
    }


def _fhir_datetime(value: str | None) -> str | None:
    if not value:
        return None
    text = value.strip()
    if "T" in text and not text.endswith("Z") and "+" not in text[10:]:
        return text + "Z"
    return text


def _drop_none(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _drop_none(item) for key, item in value.items() if item is not None}
    if isinstance(value, list):
        return [_drop_none(item) for item in value if item is not None]
    return value


def _num(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.4f}".rstrip("0").rstrip(".")
