# Changelog

All notable changes to medparse are documented here. The format follows Keep a Changelog, and the project uses semantic versioning.

## 0.1.3 - 2026-12-16

- Numeric dates take `date_order` `MDY` (the default) or `DMY` on `RulesExtractor`, `medparse.parse`, `parse_text`, and `medparse parse --date-order`. `04/02/1978` is April 2, 1978 unless you ask for day-first. ISO dates are unchanged.
- LOINC aliases `T Bili` and `Hb A1c` join the short chemistry panel (`Hgb`, `Plt`, `BUN`, `Alk Phos` were already mapped). LDL stays 2089-1.
- Medication frequencies `daily`, `BID`, `TID`, `QHS`, and `q8h` set `frequency_per_day`. The printed frequency is kept. Other strings stay null.
- The ECG digitizer no longer treats the uninked margin of a color printout as an extra QRS. Grayscale pages estimate `px_per_mm` from the grid. The module stays experimental and does not call a rhythm.
- Optional OCR adapters: `medparse[doctr]` registers `doctr`, and `medparse[paddle]` registers `paddleocr`. Imports stay lazy, and model weights are not vendored.
- README section "What could come next" lists later possibilities (handwriting, DICOM metadata, opt-in de-identification, a wider RxNorm table, OMOP export, and external evaluations). Those items are not in this release.

## 0.1.2 - 2026-12-16

- README rewritten for people who install from PyPI: `pip install medparse` first, system packages for Debian, Ubuntu, and macOS, and a Quickstart that starts with `medparse generate --out samples --seed 7` because the wheel does not bundle `samples/`.
- New section, What models and engines it uses, which says what reads each input: the `pypdf` text layer for digital PDFs, Tesseract OCR for scans and images, offline rules and starter dictionaries for extraction, the optional text LLM extractor, and the experimental ECG digitizer.
- Relative links in the README now point to the files on GitHub, so they work on the PyPI page.
- Corrected the note about PyPI publishing and updated the Docker tag example.

## 0.1.1 - 2026-12-16

- Fixed FHIR export for documents with a date-only effective time. Observation resources now use `effectiveDateTime`, which accepts a date without a time of day, instead of the invalid `effectiveDate` element that made validation fail.

## 0.1.0 - 2026-10-07

First public-quality slice. Not published to PyPI at the time. It was released to PyPI on 2026-12-16.

- Ingest digital and scanned PDFs, PNG, JPG, and TIFF. Tesseract is the default OCR engine, behind a registry other engines can join.
- Offline rule extractor for demographics, labs, vitals, medications, and problems, with confidence scores and page or box provenance.
- Optional OpenAI-compatible and Ollama extractors that request JSON Schema output.
- Flat JSON and a FHIR Bundle (Patient, Observation, Condition, MedicationStatement, DiagnosticReport, DocumentReference, Provenance), validated with `fhir.resources` R4B.
- Starter LOINC and RxNorm tables. UCUM tags, pint conversions, SI companions. Synthetic documents are tagged HTEST.
- Markdown and HTML summaries.
- DuckDB and pandas analytics, flag and trend charts.
- Experimental ECG printout digitizer, CSV and WFDB loaders, HR / RR / HRV / QRS features.
- Synthetic corpus generator, field-level benchmark, CLI, Streamlit review desk, optional Spark helper.
- Tooling: ruff, pytest, GitHub Actions, pre-commit, Dockerfile, MkDocs.
