# SPDX-License-Identifier: Apache-2.0
"""Extractor protocol. Rules and LLM backends both return ``Extraction``."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, Field

from medparse.ingest import IngestedPage
from medparse.types import ConditionRec, DocumentType, MedicationRec, ObservationRec, PatientInfo


class Extraction(BaseModel):
    document_type: DocumentType = "unknown"
    effective: str | None = None
    patient: PatientInfo = Field(default_factory=PatientInfo)
    observations: list[ObservationRec] = Field(default_factory=list)
    medications: list[MedicationRec] = Field(default_factory=list)
    conditions: list[ConditionRec] = Field(default_factory=list)
    note: str = ""
    warnings: list[str] = Field(default_factory=list)
    extractor: str = "rules"


class Extractor(Protocol):
    name: str

    def extract(self, pages: list[IngestedPage]) -> Extraction:
        """Turn page text into structured fields. Do not invent values."""
