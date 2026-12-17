# Contributing

Thanks for looking at medparse. The useful contributions are small, tested, and honest about what they measured.

## Ground rules

- Do not add real patient data, screenshots of real charts, or identifiers. Tests and fixtures stay synthetic. `medparse generate` is the way to make new pages.
- Do not claim a clinical use. Summaries, flags, and ECG features are engineering outputs.
- Keep new OCR engines and heavy dependencies behind an extra, and import them lazily.
- Match the existing style: type hints, ruff, Apache-2.0 header on new Python modules.

## Setup

Python 3.10 or newer. Tesseract and Poppler must be on `PATH` for the OCR tests.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,ecg,llm,ml,docs,ui]"
pre-commit install   # optional
ruff check src tests
pytest
```

`pytest` fails the build under 80% coverage of `src/medparse` (the Streamlit module is omitted). If you add a branch, add a test or mark it `pragma: no cover` only when it is a missing-import guard.

## Pull requests

- One change of behavior per PR when you can.
- Describe what you measured if you touch extraction or the ECG digitizer. Update `benchmarks/v0.1.json` only by re-running `medparse benchmark samples` and committing the new file. Do not hand-edit the rates.
- Update `CHANGELOG.md` under a new unreleased heading if the user-facing behavior changes.

## Good places to start

See the six scoped issues in [ROADMAP.md](ROADMAP.md).

## Reporting problems

Use the bug template. If the input might be sensitive, describe the layout (section headers, how the range was printed) and do not attach the file. Security reports go through [SECURITY.md](SECURITY.md).
