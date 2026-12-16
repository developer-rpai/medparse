# Changelog

All notable changes to medparse are documented here. The format follows Keep a Changelog, and the project uses semantic versioning.

## 0.1.1 — 2026-12-16

- Fixed FHIR export for documents with a date-only effective time. Observation resources now use `effectiveDateTime`, which accepts a date without a time of day, instead of the invalid `effectiveDate` element that made validation fail.

## 0.1.0 — 2026-10-07

First public-quality slice. Not published to PyPI.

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
