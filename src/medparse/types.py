# SPDX-License-Identifier: Apache-2.0
"""Internal document model. Flat JSON is ``model_dump`` of these types."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

Flag = Literal["", "N", "L", "H", "LL", "HH", "A"]
Gender = Literal["male", "female", "other", "unknown"]
Category = Literal["laboratory", "vital-signs"]
DocumentType = Literal[
    "lab_report",
    "discharge_summary",
    "medication_list",
    "ecg_printout",
    "unknown",
]


class BBox(BaseModel):
    """Pixel bounding box on the source page. Origin is the top-left."""

    x: float
    y: float
    width: float
    height: float


class Provenance(BaseModel):
    """Where a field was read from."""

    page: int = 1
    bbox: BBox | None = None
    snippet: str = ""
    confidence: float | None = None


class PatientInfo(BaseModel):
    family: str = ""
    given: list[str] = Field(default_factory=list)
    birth_date: str | None = None
    gender: Gender = "unknown"
    mrn: str = ""
    confidence: float = 0.0

    @property
    def display_name(self) -> str:
        given = " ".join(self.given).strip()
        if given and self.family:
            return f"{given} {self.family}"
        return given or self.family or "Unknown patient"


class ObservationRec(BaseModel):
    name: str
    loinc: str | None = None
    loinc_display: str | None = None
    value: float | None = None
    comparator: str | None = None
    unit: str | None = None
    ucum: str | None = None
    value_si: float | None = None
    unit_si: str | None = None
    reference_low: float | None = None
    reference_high: float | None = None
    flag: Flag = ""
    effective: str | None = None
    category: Category = "laboratory"
    confidence: float = 0.0
    provenance: Provenance = Field(default_factory=Provenance)


class MedicationRec(BaseModel):
    name: str
    rxnorm: str | None = None
    dose: float | None = None
    dose_unit: str | None = None
    route: str | None = None
    frequency: str | None = None
    frequency_per_day: float | None = None
    confidence: float = 0.0
    provenance: Provenance = Field(default_factory=Provenance)

    @model_validator(mode="after")
    def _fill_frequency_per_day(self) -> MedicationRec:
        from medparse.normalize.frequency import frequency_per_day

        self.frequency_per_day = frequency_per_day(self.frequency)
        return self


class ConditionRec(BaseModel):
    text: str
    onset: str | None = None
    confidence: float = 0.0
    provenance: Provenance = Field(default_factory=Provenance)


class PageText(BaseModel):
    page: int
    text: str
    width: int | None = None
    height: int | None = None


class ParsedDocument(BaseModel):
    """One parsed clinical document.

    ``to_json`` is the flat schema. ``to_fhir`` validates an R4-shaped Bundle
    with the ``fhir.resources`` R4B models (HL7's technical correction of R4;
    the resources medparse emits are the R4 elements).
    """

    document_id: str
    source_path: str
    media_type: str = "text/plain"
    document_type: DocumentType = "unknown"
    extractor: str = "rules"
    effective: str | None = None
    sha256: str = ""
    byte_size: int = 0
    synthetic_banner: bool = False
    patient: PatientInfo = Field(default_factory=PatientInfo)
    conditions: list[ConditionRec] = Field(default_factory=list)
    medications: list[MedicationRec] = Field(default_factory=list)
    observations: list[ObservationRec] = Field(default_factory=list)
    note: str = ""
    pages: list[PageText] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return self.model_dump(mode="json")

    def to_fhir(self) -> dict[str, Any]:
        from medparse.fhir_export import to_fhir

        return to_fhir(self)

    def to_markdown(self) -> str:
        from medparse.summary import to_markdown

        return to_markdown(self)

    def to_html(self) -> str:
        from medparse.summary import to_html

        return to_html(self)

    def save(self, path: str, format: str = "json") -> str:
        import json
        from pathlib import Path

        target = Path(path)
        kind = format.lower()
        if kind in {"json", "flat"}:
            target.write_text(json.dumps(self.to_json(), indent=2) + "\n", encoding="utf-8")
        elif kind == "fhir":
            target.write_text(json.dumps(self.to_fhir(), indent=2) + "\n", encoding="utf-8")
        elif kind in {"md", "markdown"}:
            target.write_text(self.to_markdown(), encoding="utf-8")
        elif kind == "html":
            target.write_text(self.to_html(), encoding="utf-8")
        else:
            from medparse.errors import MedparseError

            raise MedparseError(f"Unknown format {format!r}. Use fhir, json, md, or html.")
        return str(target)
