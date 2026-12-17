# Scope

medparse 0.1 is a local toolkit for turning clinical *documents* into structured records a data engineer can validate, join, and model. It is a portfolio project by Rakesh Ramakrishna Pai. The quality bar is a package another person can install, test, and extend. It is not a clinical product.

## In scope for 0.1

- English, printed (or print-like) documents: laboratory reports, discharge summaries, medication lists, and ECG printout headers.
- File types: PDF with a text layer, PDF that must be rasterized, PNG, JPEG, TIFF, BMP, WEBP.
- One default OCR engine (Tesseract) behind a registration API.
- One default extractor that needs no API key, plus a provider-agnostic LLM extractor.
- FHIR R4 resource shapes, validated as R4B by `fhir.resources` 8.x, and a flat JSON alternative.
- A small bundled LOINC and RxNorm lookup. Units tagged with UCUM-style codes. pint for temperature and body measures. SI companions for a short list of chemistry analytes.
- Provenance back to page and, when OCR produced word boxes, a bounding box.
- Markdown and HTML summaries.
- Cohort analytics: tidy frames, DuckDB, a few charts.
- ECG: experimental image digitizing, CSV and WFDB readers, HR / RR / SDNN / RMSSD / QRS peaks, a feature row for ML.
- A synthetic corpus with ground truth, and a field-level benchmark on that corpus.
- CLI, Python API, Streamlit review desk, optional local web UI (`medparse ui`, loopback by default, no file upload), optional Spark helper, Docker, CI, publish-ready packaging.

## Explicit non-goals

- Not a medical device. No diagnosis, no risk score meant for a patient, no treatment suggestion.
- No real PHI in the repository, the tests, the demo, or the benchmark. Do not add any.
- No de-identification module. If a document is real, medparse will not scrub it.
- No handwriting, no cursive medication lists, no stamps and overlapping annotations as a supported case.
- No DICOM pixels or structured reports.
- No OMOP CDM export.
- No claim of accuracy on MIMIC, PTB-XL, or any hospital archive. The published numbers are on the synthetic generator only.
- No terminology server. LDL and eGFR codes are documented compromises, not a full map.
- No production de-duplication of patients across a health system. MRNs are strings from the page.
- No authentication, database, or multi-tenant service.
- The package is published on PyPI (`pip install medparse`). The release workflow builds the sdist and wheel as artifacts and does not upload them itself.

## How to read the benchmark

Gold files are written by the generator from the structured cohort, not by running the parser and saving its output. That makes the digital-PDF score a real parser test. The scan and noisy scores are real OCR tests of *this* renderer: monospace, high contrast, known section headers, with a small set of augmentations. A perfect score there means the rules match that template after the OCR repairs in `ocr/cleanup.py`. It does not transfer to a different template.

## v0.2 (intended)

Shipped in 0.1.3, ahead of this list: docTR and PaddleOCR as registered engines, the `MDY`/`DMY` date-order flag (default `MDY`), and medication frequency normalization for `daily`, `BID`, `TID`, `QHS`, and `q8h`.

Still intended:

- Handwriting as an explicit experimental path, scored separately and not mixed into the v0.1 table.
- A wider RxNorm ingredient table.
- DICOM *metadata* only (study date, modality, patient module), not pixel diagnosis.
- A de-identification mode that is opt-in, tested on synthetic PHI-like tokens, and documented as incomplete.
- Evaluation harness that can point at an external folder of public or synthetic charts without copying them into git.

## v1.0 (intended)

- OMOP CDM export for the tables the 0.1 model already has: person, condition, drug exposure, measurement.
- A documented evaluation on a public ECG set such as PTB-XL for the *feature* path (WFDB in, feature table out), kept separate from printout digitizing.
- A documented evaluation on a public or MIMIC-style synthetic note set, with per-template scores and a published error analysis.
- Stable JSON Schema for the flat record, semver, and a real PyPI release only after the evaluation section is honest about what was measured.

See [ROADMAP.md](ROADMAP.md) for issues that are small enough to start.
