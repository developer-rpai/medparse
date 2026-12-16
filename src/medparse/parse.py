# SPDX-License-Identifier: Apache-2.0
"""Public parse pipeline."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from medparse._version import __version__
from medparse.about import DISCLAIMER
from medparse.errors import ExtractionError
from medparse.extract.llm import LLMExtractor, OpenAICompatibleClient
from medparse.extract.rules import RulesExtractor
from medparse.ingest import IngestedPage, ingest
from medparse.normalize.pipeline import normalize_document
from medparse.ocr.base import OCREngine
from medparse.types import PageText, ParsedDocument


def parse(
    path: str | Path,
    *,
    extractor: str = "rules",
    ocr: str = "auto",
    ocr_engine: OCREngine | None = None,
    llm_client=None,
    llm_base_url: str | None = None,
    llm_model: str | None = None,
    llm_api_key: str | None = None,
    date_order: str = "MDY",
    max_bytes: int = 25_000_000,
) -> ParsedDocument:
    """Parse one PDF or image into a :class:`ParsedDocument`.

    The default extractor is the offline rule baseline. ``extractor="llm"``
    uses an OpenAI-compatible endpoint. Pass ``llm_client`` to supply your own
    client (including :class:`medparse.extract.llm.OllamaClient`).

    ``date_order`` is ``MDY`` (the default) or ``DMY``. Numeric dates such as
    ``04/02/1978`` follow that order. ISO dates do not.
    """

    loaded = ingest(path, ocr=ocr, engine=ocr_engine, max_bytes=max_bytes)
    return _from_pages(
        loaded.pages,
        source_path=loaded.path,
        media_type=loaded.media_type,
        sha256=loaded.sha256,
        byte_size=loaded.byte_size,
        ocr_engine=loaded.ocr_engine,
        warnings=loaded.warnings,
        extractor=extractor,
        llm_client=llm_client,
        llm_base_url=llm_base_url,
        llm_model=llm_model,
        llm_api_key=llm_api_key,
        date_order=date_order,
    )


def parse_text(
    text: str,
    *,
    source_name: str = "inline.txt",
    extractor: str = "rules",
    llm_client=None,
    llm_base_url: str | None = None,
    llm_model: str | None = None,
    llm_api_key: str | None = None,
    date_order: str = "MDY",
) -> ParsedDocument:
    """Parse a document that is already text. Useful for tests and digital notes.

    ``date_order`` matches :func:`parse`: ``MDY`` by default, or ``DMY``.
    """

    pages = [IngestedPage(page=1, text=text or "")]
    return _from_pages(
        pages,
        source_path=source_name,
        media_type="text/plain",
        sha256="",
        byte_size=len(text.encode("utf-8")),
        ocr_engine=None,
        warnings=[],
        extractor=extractor,
        llm_client=llm_client,
        llm_base_url=llm_base_url,
        llm_model=llm_model,
        llm_api_key=llm_api_key,
        date_order=date_order,
    )


def _from_pages(
    pages: list[IngestedPage],
    *,
    source_path: str,
    media_type: str,
    sha256: str,
    byte_size: int,
    ocr_engine: str | None,
    warnings: list[str],
    extractor: str,
    llm_client,
    llm_base_url: str | None,
    llm_model: str | None,
    llm_api_key: str | None,
    date_order: str,
) -> ParsedDocument:
    engine = _build_extractor(
        extractor,
        llm_client=llm_client,
        llm_base_url=llm_base_url,
        llm_model=llm_model,
        llm_api_key=llm_api_key,
        date_order=date_order,
    )
    extracted = engine.extract(pages)
    blob = "\n".join(page.text for page in pages)
    synthetic = "SYNTHETIC DOCUMENT" in blob.upper() and "NOT REAL PHI" in blob.upper()
    observations = []
    for obs in extracted.observations:
        if obs.effective is None and extracted.effective:
            observations.append(obs.model_copy(update={"effective": extracted.effective}))
        else:
            observations.append(obs)
    doc = ParsedDocument(
        document_id=uuid4().hex,
        source_path=source_path,
        media_type=media_type,
        document_type=extracted.document_type,
        extractor=extracted.extractor,
        effective=extracted.effective,
        sha256=sha256,
        byte_size=byte_size,
        synthetic_banner=synthetic,
        patient=extracted.patient,
        conditions=extracted.conditions,
        medications=extracted.medications,
        observations=observations,
        note=extracted.note,
        pages=[
            PageText(page=page.page, text=page.text, width=page.width, height=page.height) for page in pages
        ],
        warnings=[*warnings, *extracted.warnings],
        meta={
            "medparse_version": __version__,
            "ocr_engine": ocr_engine,
            "disclaimer": DISCLAIMER,
        },
    )
    return normalize_document(doc)


def _build_extractor(
    name: str,
    *,
    llm_client,
    llm_base_url: str | None,
    llm_model: str | None,
    llm_api_key: str | None,
    date_order: str,
):
    key = (name or "rules").strip().lower()
    if key == "rules":
        return RulesExtractor(date_order=date_order)
    if key != "llm":
        raise ExtractionError(f"Unknown extractor {name!r}. Use 'rules' or 'llm'.")
    if llm_client is None:
        kwargs = {}
        if llm_base_url:
            kwargs["base_url"] = llm_base_url
        if llm_model:
            kwargs["model"] = llm_model
        if llm_api_key:
            kwargs["api_key"] = llm_api_key
        llm_client = OpenAICompatibleClient(**kwargs)
    return LLMExtractor(llm_client, date_order=date_order)
