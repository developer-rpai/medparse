# Contributing

Thanks for looking at medparse. The useful contributions are small, tested, and honest about what they measured.

## Your first parser change in under 15 minutes

1. **Fork and clone** (about 2 minutes):

   ```bash
   git clone https://github.com/<your-username>/medparse.git
   cd medparse
   git remote add upstream https://github.com/developer-rpai/medparse.git
   ```

2. **Set up and run the tests** (about 5 minutes). Python 3.10 or newer. Tesseract and Poppler must be on `PATH` for the OCR tests.

   ```bash
   # Debian / Ubuntu
   sudo apt-get install tesseract-ocr tesseract-ocr-eng poppler-utils

   python -m venv .venv
   source .venv/bin/activate
   pip install -e ".[dev,ecg,llm,ml,ui]"
   ruff check src tests
   pytest
   ```

3. **Start from the template** (about 5 minutes). Copy [templates/custom_lab_parser_template.py](templates/custom_lab_parser_template.py) and run it:

   ```bash
   python templates/custom_lab_parser_template.py
   cp templates/custom_lab_parser_template.py my_lab_adapter.py
   ```

   The template rewrites a "colon" lab layout into the spaced layout medparse already reads, then calls `medparse.parse_text`. Change `ROW_RE` and `rewrite_line` for the layout you care about. Use synthetic text only.

4. **Add a test and open a pull request** (about 3 minutes):

   ```bash
   git checkout -b my-lab-adapter
   pytest
   git commit -am "Add adapter for <layout> lab reports"
   git push origin my-lab-adapter
   ```

   Then open a pull request against `main` on GitHub.

Good first issues are listed under the [`good first issue`](https://github.com/developer-rpai/medparse/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) label. Comment on one to say you are working on it.

## Ground rules

- Do not add real patient data, screenshots of real charts, or identifiers. Tests and fixtures stay synthetic. `medparse generate` is the way to make new pages.
- Do not claim a clinical use. Summaries, flags, and ECG features are engineering outputs.
- Keep new OCR engines and heavy dependencies behind an extra, and import them lazily.
- Match the existing style: type hints, ruff, Apache-2.0 header on new Python modules.

## Pull requests

- One change of behavior per PR when you can.
- Describe what you measured if you touch extraction or the ECG digitizer. Update `benchmarks/v0.1.json` only by re-running `medparse benchmark samples` and committing the new file. Do not hand-edit the rates.
- Update `CHANGELOG.md` under a new unreleased heading if the user-facing behavior changes.

## Reporting problems

Use the bug template. If the input might be sensitive, describe the layout (section headers, how the range was printed) and do not attach the file. Security reports go through [SECURITY.md](SECURITY.md).
