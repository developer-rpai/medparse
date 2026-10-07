# SPDX-License-Identifier: Apache-2.0
"""Load PDFs and page images into text, optionally OCRing scans."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageSequence

from medparse.errors import MedparseError, OCRUnavailableError, UnsupportedSourceError
from medparse.ocr.base import OCREngine, WordBox, get_engine
from medparse.ocr.cleanup import cleanup_text

MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".bmp": "image/bmp",
    ".webp": "image/webp",
}

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}


@dataclass
class IngestedPage:
    page: int
    text: str
    words: list[WordBox] = field(default_factory=list)
    width: int | None = None
    height: int | None = None


@dataclass
class IngestedDocument:
    path: str
    media_type: str
    pages: list[IngestedPage]
    sha256: str
    byte_size: int
    ocr_engine: str | None
    warnings: list[str] = field(default_factory=list)


def ingest(
    path: str | Path,
    *,
    ocr: str = "auto",
    engine: OCREngine | None = None,
    max_bytes: int = 25_000_000,
) -> IngestedDocument:
    """Load a document.

    ``ocr`` is ``auto`` (OCR only when the text layer is thin), ``off``,
    ``force``, or the name of a registered engine (which forces OCR).
    """

    source = Path(path)
    if not source.is_file():
        raise UnsupportedSourceError(f"File not found: {source}")
    size = source.stat().st_size
    if size == 0:
        raise UnsupportedSourceError(f"File is empty: {source}")
    if size > max_bytes:
        raise UnsupportedSourceError(f"{source.name} is {size} bytes. The default limit is {max_bytes}.")
    suffix = source.suffix.lower()
    media = MEDIA_TYPES.get(suffix)
    if media is None:
        if suffix in {".csv", ".hea", ".dat"}:
            raise UnsupportedSourceError(f"{suffix} is a waveform file. Use medparse.ecg or `medparse ecg`.")
        raise UnsupportedSourceError(f"Unsupported type {suffix or '(none)'}. Use PDF, PNG, JPG, or TIFF.")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    mode, engine_name = _ocr_mode(ocr)
    active = engine
    if mode == "force" and active is None:
        active = get_engine(engine_name or "tesseract")

    warnings: list[str] = []
    if suffix == ".pdf":
        pages, used = _ingest_pdf(source, mode=mode, engine=active, warnings=warnings)
    else:
        pages, used = _ingest_image(source, mode=mode, engine=active, warnings=warnings)

    return IngestedDocument(
        path=str(source),
        media_type=media,
        pages=pages,
        sha256=digest,
        byte_size=size,
        ocr_engine=used,
        warnings=warnings,
    )


def _ocr_mode(ocr: str) -> tuple[str, str | None]:
    key = (ocr or "auto").strip().lower()
    if key in {"auto", "off", "force"}:
        return key, "tesseract" if key == "force" else None
    return "force", key


def _text_is_useful(text: str) -> bool:
    return sum(character.isalnum() for character in text) >= 40


def _ingest_pdf(
    path: Path,
    *,
    mode: str,
    engine: OCREngine | None,
    warnings: list[str],
) -> tuple[list[IngestedPage], str | None]:
    embedded = _pdf_text_pages(path)
    if mode == "off" or (mode == "auto" and all(_text_is_useful(page) for page in embedded)):
        pages = [
            IngestedPage(page=index, text=cleanup_text(text)) for index, text in enumerate(embedded, start=1)
        ]
        return pages, None
    if engine is None:
        engine = get_engine("tesseract")
    try:
        images = rasterize_pdf(path)
    except (OCRUnavailableError, MedparseError) as exc:
        if embedded and any(page.strip() for page in embedded):
            warnings.append(f"Could not rasterize PDF ({exc}). Using the text layer.")
            return (
                [
                    IngestedPage(page=index, text=cleanup_text(text))
                    for index, text in enumerate(embedded, start=1)
                ],
                None,
            )
        raise
    pages: list[IngestedPage] = []
    for index, image in enumerate(images, start=1):
        result = engine.recognize(image)
        for word in result.words:
            word.page = index
        text = result.text
        if not text and index <= len(embedded):
            text = cleanup_text(embedded[index - 1])
        pages.append(
            IngestedPage(
                page=index,
                text=text,
                words=result.words,
                width=result.width,
                height=result.height,
            )
        )
    return pages, engine.name


def _ingest_image(
    path: Path,
    *,
    mode: str,
    engine: OCREngine | None,
    warnings: list[str],
) -> tuple[list[IngestedPage], str | None]:
    if mode == "off":
        warnings.append("OCR is off, so this image has no text layer to read.")
        with Image.open(path) as handle:
            width, height = handle.size
        return [IngestedPage(page=1, text="", width=width, height=height)], None
    if engine is None:
        engine = get_engine("tesseract")
    pages: list[IngestedPage] = []
    with Image.open(path) as handle:
        frames = [frame.convert("RGB") for frame in ImageSequence.Iterator(handle)]
    for index, frame in enumerate(frames, start=1):
        result = engine.recognize(frame)
        for word in result.words:
            word.page = index
        pages.append(
            IngestedPage(
                page=index,
                text=result.text,
                words=result.words,
                width=result.width,
                height=result.height,
            )
        )
    return pages, engine.name


def _pdf_text_pages(path: Path) -> list[str]:
    if shutil.which("pdftotext"):
        proc = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            check=False,
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            parts = [part.strip("\n") for part in proc.stdout.split("\f")]
            pages = [part for part in parts if part.strip()]
            if pages:
                return pages
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover
        raise MedparseError("pypdf is required to read digital PDFs.") from exc
    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        raise UnsupportedSourceError(f"Could not open PDF {path.name}: {exc}") from exc
    if reader.is_encrypted:
        raise UnsupportedSourceError(f"{path.name} is encrypted. Decrypt it before parsing.")
    return [(page.extract_text() or "") for page in reader.pages] or [""]


def rasterize_pdf(path: Path, dpi: int = 200) -> list[Image.Image]:
    """Render PDF pages with Poppler's pdftoppm."""

    if shutil.which("pdftoppm") is None:
        raise OCRUnavailableError("pdftoppm (poppler-utils) is required to OCR a scanned or forced PDF.")
    with tempfile.TemporaryDirectory(prefix="medparse-pdf-") as tmp:
        prefix = str(Path(tmp) / "page")
        proc = subprocess.run(
            ["pdftoppm", "-png", "-r", str(dpi), str(path), prefix],
            check=False,
            capture_output=True,
        )
        if proc.returncode != 0:
            detail = proc.stderr.decode("utf-8", errors="replace")[:400]
            raise MedparseError(f"pdftoppm failed for {path.name}: {detail}")
        images: list[Image.Image] = []
        for file in sorted(Path(tmp).glob("page*.png")):
            with Image.open(file) as handle:
                handle.load()
                images.append(handle.convert("RGB"))
        if not images:
            raise MedparseError(f"pdftoppm produced no pages for {path.name}.")
        return images
