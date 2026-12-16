# SPDX-License-Identifier: Apache-2.0
"""Optional LLM extractor.

The client interface is provider-agnostic. ``OpenAICompatibleClient`` talks to
any server that implements ``POST /chat/completions``, including the OpenAI
API and a local Ollama server (``OllamaClient``). Output is constrained with
a JSON schema, then validated into the same structures the rule extractor uses.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from medparse.errors import ExtractionError
from medparse.extract.base import Extraction
from medparse.extract.rules import _document_type, _gender, _parse_datetime, _split_name, normalize_date_order
from medparse.ingest import IngestedPage
from medparse.types import ConditionRec, MedicationRec, ObservationRec, PatientInfo, Provenance


class _LLMPatient(BaseModel):
    family: str = ""
    given: list[str] = Field(default_factory=list)
    birth_date: str | None = None
    gender: str = "unknown"
    mrn: str = ""
    confidence: float = 0.6


class _LLMObservation(BaseModel):
    name: str
    value: float | None = None
    unit: str | None = None
    reference_low: float | None = None
    reference_high: float | None = None
    flag: str = ""
    category: str = "laboratory"
    confidence: float = 0.6
    snippet: str = ""


class _LLMMedication(BaseModel):
    name: str
    dose: float | None = None
    dose_unit: str | None = None
    route: str | None = None
    frequency: str | None = None
    confidence: float = 0.6
    snippet: str = ""


class _LLMCondition(BaseModel):
    text: str
    confidence: float = 0.6
    snippet: str = ""


class _LLMPayload(BaseModel):
    document_type: str = "unknown"
    effective: str | None = None
    patient: _LLMPatient = Field(default_factory=_LLMPatient)
    observations: list[_LLMObservation] = Field(default_factory=list)
    medications: list[_LLMMedication] = Field(default_factory=list)
    conditions: list[_LLMCondition] = Field(default_factory=list)
    note: str = ""


class LLMClient(Protocol):
    def complete_json(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        """Return a JSON object matching ``schema``."""


class OpenAICompatibleClient:
    """Chat-completions client. Reads ``MEDPARSE_LLM_API_KEY`` or ``OPENAI_API_KEY``."""

    def __init__(
        self,
        *,
        base_url: str = "https://api.openai.com/v1",
        api_key: str | None = None,
        model: str = "gpt-4o-mini",
        timeout: float = 60.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = (
            api_key or os.environ.get("MEDPARSE_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY", "")
        )
        self.model = model
        self.timeout = timeout

    def complete_json(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        try:
            import httpx
        except ImportError as exc:  # pragma: no cover
            raise ExtractionError("Install the llm extra: pip install 'medparse[llm]'.") from exc
        if not self.api_key:
            raise ExtractionError(
                "No API key. Set MEDPARSE_LLM_API_KEY or pass api_key=. For Ollama use api_key='ollama'."
            )
        url = f"{self.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        messages = [
            {
                "role": "system",
                "content": (
                    "You extract structured data from clinical document text. "
                    "Return only JSON matching the schema. Do not invent values. "
                    "Omit anything that is not written in the document. "
                    "Confidence is a number from 0 to 1."
                ),
            },
            {"role": "user", "content": prompt},
        ]
        body: dict[str, Any] = {
            "model": self.model,
            "temperature": 0,
            "messages": messages,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "medparse_extraction", "schema": schema},
            },
        }
        with httpx.Client(timeout=self.timeout) as client:
            response = client.post(url, headers=headers, json=body)
            if response.status_code == 400:
                body["response_format"] = {"type": "json_object"}
                response = client.post(url, headers=headers, json=body)
            if response.status_code >= 400:
                detail = response.text[:300]
                raise ExtractionError(f"LLM request failed ({response.status_code}): {detail}")
        payload = response.json()
        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ExtractionError("LLM response did not include a message.") from exc
        return _load_json_object(content)


class OllamaClient(OpenAICompatibleClient):
    """Ollama's OpenAI-compatible endpoint. Default model is llama3.1."""

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:11434/v1",
        model: str = "llama3.1",
        api_key: str = "ollama",
        timeout: float = 120.0,
    ) -> None:
        super().__init__(base_url=base_url, api_key=api_key, model=model, timeout=timeout)


class LLMExtractor:
    name = "llm"

    def __init__(self, client: LLMClient, date_order: str = "MDY") -> None:
        self.client = client
        self.date_order = normalize_date_order(date_order)

    def extract(self, pages: list[IngestedPage]) -> Extraction:
        text = "\n\n".join(f"--- page {page.page} ---\n{page.text}" for page in pages)
        truncated = False
        if len(text) > 12000:
            text = text[:12000]
            truncated = True
        schema = _LLMPayload.model_json_schema()
        prompt = (
            "Extract the clinical document into the JSON schema.\n"
            "document_type is one of lab_report, discharge_summary, "
            "medication_list, ecg_printout, unknown.\n"
            "Dates are ISO 8601. gender is male, female, other, or unknown.\n"
            "flag is H, L, HH, LL, A, N, or empty.\n"
            "category is laboratory or vital-signs.\n\n"
            f"SCHEMA:\n{json.dumps(schema)}\n\nDOCUMENT:\n{text}"
        )
        raw = self.client.complete_json(prompt, schema)
        try:
            payload = _LLMPayload.model_validate(raw)
        except ValidationError as exc:
            raise ExtractionError(f"LLM JSON did not match the schema: {exc}") from exc
        warnings = []
        if truncated:
            warnings.append("Document text was truncated to 12000 characters before the LLM call.")
        return _to_extraction(payload, pages, warnings, date_order=self.date_order)


def _load_json_object(content: str) -> dict[str, Any]:
    text = content.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise ExtractionError("LLM response was not JSON.") from None
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise ExtractionError(f"LLM response was not JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ExtractionError("LLM JSON root must be an object.")
    return data


def _to_extraction(
    payload: _LLMPayload,
    pages: list[IngestedPage],
    warnings: list[str],
    date_order: str = "MDY",
) -> Extraction:
    family = payload.patient.family
    given = list(payload.patient.given)
    if not family and given:
        family, given = _split_name(" ".join(given))
    gender = _gender(payload.patient.gender)
    birth = payload.patient.birth_date
    if birth:
        birth = _parse_datetime(birth, date_order=date_order) or birth
        if "T" in birth:
            birth = birth.split("T", 1)[0]
    patient = PatientInfo(
        family=family,
        given=given,
        birth_date=birth,
        gender=gender,  # type: ignore[arg-type]
        mrn=payload.patient.mrn,
        confidence=_clip(payload.patient.confidence),
    )
    observations = []
    for item in payload.observations:
        category = item.category if item.category in {"laboratory", "vital-signs"} else "laboratory"
        flag = item.flag if item.flag in {"", "N", "L", "H", "LL", "HH", "A"} else ""
        observations.append(
            ObservationRec(
                name=item.name,
                value=item.value,
                unit=item.unit,
                reference_low=item.reference_low,
                reference_high=item.reference_high,
                flag=flag,  # type: ignore[arg-type]
                category=category,  # type: ignore[arg-type]
                confidence=_clip(item.confidence),
                provenance=Provenance(page=pages[0].page if pages else 1, snippet=item.snippet[:240]),
            )
        )
    medications = [
        MedicationRec(
            name=item.name,
            dose=item.dose,
            dose_unit=item.dose_unit,
            route=item.route.upper() if item.route else None,
            frequency=item.frequency,
            confidence=_clip(item.confidence),
            provenance=Provenance(page=pages[0].page if pages else 1, snippet=item.snippet[:240]),
        )
        for item in payload.medications
    ]
    conditions = [
        ConditionRec(
            text=item.text,
            confidence=_clip(item.confidence),
            provenance=Provenance(page=pages[0].page if pages else 1, snippet=item.snippet[:240]),
        )
        for item in payload.conditions
        if item.text.strip()
    ]
    doc_type = payload.document_type
    if doc_type not in {
        "lab_report",
        "discharge_summary",
        "medication_list",
        "ecg_printout",
        "unknown",
    }:
        blob = "\n".join(page.text for page in pages)
        doc_type = _document_type(blob)
    effective = _parse_datetime(payload.effective, date_order=date_order) if payload.effective else None
    return Extraction(
        document_type=doc_type,  # type: ignore[arg-type]
        effective=effective,
        patient=patient,
        observations=observations,
        medications=medications,
        conditions=conditions,
        note=payload.note,
        warnings=warnings,
        extractor="llm",
    )


def _clip(value: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.6
    return round(max(0.0, min(number, 1.0)), 2)
