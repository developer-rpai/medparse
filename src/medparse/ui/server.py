# SPDX-License-Identifier: Apache-2.0
"""Local HTTP API and the self-contained page. No outbound calls."""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response

from medparse import __version__
from medparse.about import DISCLAIMER
from medparse.ecg import compute_features, digitize_image, load_waveform
from medparse.errors import ExtractionError, MedparseError
from medparse.extract.rules import normalize_date_order
from medparse.parse import parse
from medparse.ui.catalog import LOCAL_BANNER, SAMPLE_SPECS, engine_catalog
from medparse.ui.samples import load_sample, sample_ids

MAX_UPLOAD_BYTES = 25_000_000
_DOCUMENT_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
_ECG_SUFFIXES = {".csv", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
_IMAGE_SUFFIXES = _ECG_SUFFIXES - {".csv"}
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")
_CSP = (
    "default-src 'none'; "
    "script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; "
    "img-src data: blob:; "
    "connect-src 'self'; "
    "base-uri 'none'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)
ECG_DISCLAIMER = "Experimental. Not a diagnostic tool."


def create_app() -> FastAPI:
    """Build the local app. Interactive docs are off so the page stays offline."""

    app = FastAPI(
        title="medparse",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.middleware("http")
    async def _local_headers(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = _CSP
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        page = _page_html()
        return HTMLResponse(page)

    @app.get("/favicon.ico")
    def favicon() -> Response:
        return Response(status_code=204)

    @app.get("/api/meta")
    def meta() -> dict:
        return {
            "version": __version__,
            "local_only": True,
            "banner": LOCAL_BANNER,
            "disclaimer": DISCLAIMER,
            "extractor": "rules",
            "date_orders": ["MDY", "DMY"],
            "modes": [
                {"id": "document", "label": "Document Parse"},
                {
                    "id": "ecg",
                    "label": "Experimental ECG Digitizer",
                    "experimental": True,
                    "disclaimer": ECG_DISCLAIMER,
                },
            ],
            "engines": engine_catalog(),
            "samples": SAMPLE_SPECS,
            "max_upload_bytes": MAX_UPLOAD_BYTES,
        }

    @app.post("/api/parse")
    async def parse_endpoint(
        mode: str = Form("document"),
        date_order: str = Form("MDY"),
        ocr: str = Form("auto"),
        sample: str = Form(""),
        file: UploadFile | None = File(None),
    ) -> JSONResponse:
        mode_key = _mode(mode)
        upload = await _read_upload(file)
        sample_id = sample.strip().lower()
        if upload is not None and sample_id:
            raise HTTPException(
                status_code=400,
                detail="Send a file or a built-in sample, not both.",
            )
        if upload is None and not sample_id:
            raise HTTPException(
                status_code=400,
                detail="Choose a built-in sample or drop a file.",
            )
        if upload is not None:
            filename, data = upload
        else:
            if sample_id not in sample_ids():
                raise HTTPException(status_code=400, detail=f"Unknown sample {sample_id!r}.")
            filename, data = load_sample(sample_id)
            filename = safe_filename(filename, fallback=sample_id)
        if mode_key == "document":
            date_key = _parse_date_order(date_order)
            ocr_key = _require_engine(ocr)
        else:
            date_key = "MDY"
            ocr_key = "auto"
        _check_suffix(filename, mode_key)
        path = _materialize(filename, data)
        try:
            if mode_key == "document":
                payload = _document_result(path, filename, date_order=date_key, ocr=ocr_key)
            else:
                payload = _ecg_result(path, filename)
        except MedparseError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            _cleanup(path)
        return JSONResponse(payload)

    return app


def safe_filename(name: str, *, fallback: str) -> str:
    """Keep a display name that cannot escape the temp directory."""

    base = Path(name or "").name
    suffix = Path(base).suffix.lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,8}", suffix):
        suffix = ""
    stem = _SAFE_NAME.sub("_", Path(base).stem).strip("._")[:64]
    if not stem:
        stem = fallback
    return stem + suffix


def _page_html() -> str:
    from importlib.resources import files

    raw = files("medparse.ui").joinpath("index.html").read_text(encoding="utf-8")
    return raw.replace("__MEDPARSE_VERSION__", __version__).replace("__LOCAL_BANNER__", LOCAL_BANNER)


def _mode(value: str) -> str:
    key = (value or "").strip().lower()
    if key in {"document", "parse"}:
        return "document"
    if key in {"ecg", "digitizer"}:
        return "ecg"
    raise HTTPException(
        status_code=400,
        detail="mode must be 'document' or 'ecg'.",
    )


def _parse_date_order(value: str) -> str:
    try:
        return normalize_date_order(value)
    except ExtractionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _require_engine(ocr: str) -> str:
    key = (ocr or "").strip().lower()
    catalog = {str(item["id"]): item for item in engine_catalog()}
    item = catalog.get(key)
    if item is None:
        known = ", ".join(sorted(catalog))
        raise HTTPException(status_code=400, detail=f"Unknown OCR engine {ocr!r}. Choices: {known}.")
    if not item["available"]:
        raise HTTPException(status_code=400, detail=f"{item['label']} is not available. {item['detail']}")
    return key


def _check_suffix(filename: str, mode: str) -> str:
    suffix = Path(filename).suffix.lower()
    allowed = _ECG_SUFFIXES if mode == "ecg" else _DOCUMENT_SUFFIXES
    if suffix in allowed:
        return suffix
    if mode == "ecg":
        detail = (
            "ECG mode reads a CSV waveform or a printout image (PNG, JPG, TIFF). Use Document Parse for PDFs."
        )
    else:
        detail = (
            "Document Parse reads a PDF or a page image (PNG, JPG, TIFF). "
            "Use the Experimental ECG Digitizer for a CSV waveform."
        )
    raise HTTPException(status_code=400, detail=detail)


async def _read_upload(file: UploadFile | None) -> tuple[str, bytes] | None:
    if file is None:
        return None
    name = (file.filename or "").strip()
    data = await file.read()
    await file.close()
    if not name and not data:
        return None
    if not data:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"The file is {len(data)} bytes. The limit is {MAX_UPLOAD_BYTES} bytes.",
        )
    return safe_filename(name, fallback="upload"), data


def _materialize(filename: str, data: bytes) -> Path:
    folder = Path(tempfile.mkdtemp(prefix="medparse-ui-"))
    path = folder / filename
    try:
        path.write_bytes(data)
    except OSError:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return path


def _cleanup(path: Path | None) -> None:
    if path is None:
        return
    folder = path.parent
    if folder.name.startswith("medparse-ui-"):
        shutil.rmtree(folder, ignore_errors=True)
        return
    path.unlink(missing_ok=True)


def _document_result(path: Path, filename: str, *, date_order: str, ocr: str) -> dict:
    document = parse(path, ocr=ocr, extractor="rules", date_order=date_order)
    fhir = document.to_fhir()
    _scrub_fhir(fhir, filename)
    shown = document.model_copy(update={"source_path": filename})
    patient = shown.patient
    return {
        "mode": "document",
        "filename": filename,
        "document_type": shown.document_type,
        "effective": shown.effective,
        "extractor": "rules",
        "date_order": date_order,
        "ocr": ocr,
        "ocr_engine": shown.meta.get("ocr_engine"),
        "synthetic_banner": shown.synthetic_banner,
        "warnings": shown.warnings,
        "patient": {
            "name": patient.display_name,
            "family": patient.family,
            "given": patient.given,
            "birth_date": patient.birth_date,
            "gender": patient.gender,
            "mrn": patient.mrn,
        },
        "observations": [_observation(item) for item in shown.observations],
        "medications": [_medication(item) for item in shown.medications],
        "conditions": [{"text": item.text, "onset": item.onset} for item in shown.conditions],
        "markdown": shown.to_markdown(),
        "fhir": fhir,
    }


def _observation(item) -> dict:
    return {
        "name": item.name,
        "loinc": item.loinc,
        "value": item.value,
        "unit": item.unit,
        "ucum": item.ucum,
        "value_si": item.value_si,
        "unit_si": item.unit_si,
        "reference_low": item.reference_low,
        "reference_high": item.reference_high,
        "flag": item.flag,
        "category": item.category,
        "effective": item.effective,
    }


def _medication(item) -> dict:
    return {
        "name": item.name,
        "rxnorm": item.rxnorm,
        "dose": item.dose,
        "dose_unit": item.dose_unit,
        "route": item.route,
        "frequency": item.frequency,
        "frequency_per_day": item.frequency_per_day,
    }


def _scrub_fhir(bundle: dict, filename: str) -> None:
    """Drop the temp-file URL. The hash and size stay; the file is about to be deleted."""

    for entry in bundle.get("entry") or []:
        resource = entry.get("resource") or {}
        if resource.get("resourceType") != "DocumentReference":
            continue
        for content in resource.get("content") or []:
            attachment = content.get("attachment") or {}
            attachment["title"] = filename
            attachment.pop("url", None)


def _ecg_result(path: Path, filename: str) -> dict:
    suffix = path.suffix.lower()
    notes: list[str] = []
    experimental_trace = False
    if suffix in _IMAGE_SUFFIXES:
        digitized = digitize_image(path)
        signal = digitized.as_array()
        sampling_rate = float(digitized.sampling_rate)
        experimental_trace = True
        notes.extend(digitized.notes)
    else:
        signal, sampling_rate = load_waveform(path)
        signal = np.asarray(signal, dtype=float)
    if signal.size == 0:
        raise HTTPException(status_code=400, detail="The ECG file did not contain a waveform.")
    features = compute_features(
        signal,
        sampling_rate,
        method="builtin",
        experimental_trace=experimental_trace,
    )
    features.notes = notes + features.notes
    return {
        "mode": "ecg",
        "experimental": True,
        "experimental_trace": experimental_trace,
        "diagnostic": False,
        "disclaimer": ECG_DISCLAIMER,
        "filename": filename,
        "features": features.model_dump(mode="json"),
        "signal": _downsample(signal, sampling_rate, features.qrs_peaks),
    }


def _downsample(signal: np.ndarray, sampling_rate: float, peaks: list[int], *, max_points: int = 900) -> dict:
    values = np.asarray(signal, dtype=float).reshape(-1)
    count = int(values.size)
    if count == 0:
        return {"time_s": [], "signal_mv": [], "peaks_s": []}
    step = max(1, int(np.ceil(count / max_points)))
    indices = set(range(0, count, step))
    indices.update(int(peak) for peak in peaks if 0 <= int(peak) < count)
    ordered = sorted(indices)
    kept_peaks = [int(peak) for peak in peaks if 0 <= int(peak) < count]
    return {
        "time_s": [round(index / sampling_rate, 4) for index in ordered],
        "signal_mv": [round(float(values[index]), 5) for index in ordered],
        "peaks_s": [round(peak / sampling_rate, 4) for peak in kept_peaks],
    }
