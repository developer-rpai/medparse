# Roadmap

v0.1 is the pipeline in [SCOPE.md](SCOPE.md): ingest, rules extraction, FHIR, summaries, analytics, an experimental ECG digitizer, and a synthetic benchmark. Later versions add engines and evaluations. They do not turn medparse into a device.

## Good first issues

Each of these is scoped so a new contributor can finish it without redesigning the pipeline. Comment on the issue (or open one from this list) before starting, and add a test that uses synthetic text only.

1. **docTR engine adapter.** Implement `OCREngine` in a new module `src/medparse/ocr/doctr.py`, register it as `"doctr"`, and keep the import inside the class so Tesseract users do not need the dependency. Add an extra `medparse[doctr]`. Test with a fake recognize result, the same way `tests/test_pipeline.py` tests the `"fake"` engine. Do not vendor model weights.

2. **PaddleOCR engine adapter.** Same shape as the docTR issue, name `"paddleocr"`, extra `medparse[paddle]`. Document the CPU install command and skip the test when the package is absent.

3. **LOINC synonyms for a short chemistry panel.** Extend `src/medparse/data/loinc.json` with aliases that show up on real-looking reports but are still the same code: `Hgb`, `Plt`, `BUN`, `Alk Phos`, `T Bili`, `Hb A1c`. Add a row to `tests/test_rules_and_units.py`. Do not add a second code for LDL. The direct-assay choice (2089-1) stays until a flag distinguishes calculated LDL.

4. **Day-first dates.** `RulesExtractor` currently reads `04/02/1978` as 2 April 1978 (month-first). Add `date_order="MDY"|"DMY"` on the extractor and on `medparse.parse`, default `MDY`. Test both readings of the same string. Document the default in the README so it cannot surprise anyone.

5. **Frequency normalizer.** Map `daily`, `BID`, `TID`, `QHS`, `q8h` on `MedicationRec` to a structured `frequency_per_day: float | None`, leaving the original text in `frequency`. Unknown strings stay `None` and must not guess. Test the map. Do not invent RxNorm dose-form codes.

6. **ECG grid on a grayscale photocopy.** `digitize_image` already falls back when the page is not red. Add one synthetic grayscale printout in the ECG tests and assert that `px_per_mm` is estimated rather than left at the 10 px/mm default. Keep `experimental=True`. Do not claim a rhythm.

## Later, not good-first

- Handwriting and stamp removal.
- DICOM metadata (no pixels).
- Opt-in de-identification, evaluated only on synthetic tokens.
- OMOP CDM export.
- External evaluations (MIMIC-style synthetic notes, PTB-XL features) reported separately from `benchmarks/v0.1.json`.
- Publishing the wheel to PyPI. The release workflow builds artifacts and stops there on purpose.

## What will not be built

A diagnostic model, a prior-authorization writer, a patient-facing chat, or a hosted service that accepts uploads of real charts.
