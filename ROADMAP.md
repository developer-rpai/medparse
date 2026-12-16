# Roadmap

v0.1 is the pipeline in [SCOPE.md](SCOPE.md): ingest, rules extraction, FHIR, summaries, analytics, an experimental ECG digitizer, and a synthetic benchmark. Later versions add engines and evaluations. They do not turn medparse into a device.

## Good first issues

The six issues that were listed here shipped in 0.1.3: the docTR and PaddleOCR adapters, the short chemistry-panel LOINC aliases, `date_order` (`MDY` by default, which reads `04/02/1978` as 2 April 1978), medication `frequency_per_day`, and a grayscale ECG grid test. See [CHANGELOG.md](CHANGELOG.md).

## Later, not good-first

- Handwriting and stamp removal.
- DICOM metadata (no pixels).
- Opt-in de-identification, evaluated only on synthetic tokens.
- OMOP CDM export.
- External evaluations (MIMIC-style synthetic notes, PTB-XL features) reported separately from `benchmarks/v0.1.json`.

## What will not be built

A diagnostic model, a prior-authorization writer, a patient-facing chat, or a hosted service that accepts uploads of real charts.
