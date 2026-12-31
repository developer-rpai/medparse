# medparse

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/developer-rpai/medparse/blob/main/notebooks/quickstart.ipynb)
[![PyPI](https://img.shields.io/pypi/v/medparse)](https://pypi.org/project/medparse/)
[![CI](https://img.shields.io/github/actions/workflow/status/developer-rpai/medparse/ci.yml?branch=main&label=CI)](https://github.com/developer-rpai/medparse/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB)](https://www.python.org/)
[![Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue)](https://github.com/developer-rpai/medparse/blob/main/LICENSE)
[![FHIR R4 / R4B](https://img.shields.io/badge/FHIR-R4%20%2F%20R4B-6f42c1)](https://github.com/developer-rpai/medparse/blob/main/docs/fhir.md)
[![v0.1.6](https://img.shields.io/badge/version-0.1.6-0e6b66)](https://github.com/developer-rpai/medparse/blob/main/CHANGELOG.md)


Local parsing of clinical documents for analytics and machine learning. medparse reads a PDF or a page image, extracts labs, vitals, medications, and problems, and writes a validated FHIR bundle, a flat JSON record, a readable summary, and tables you can query. An experimental ECG module turns a printout into a one-dimensional trace and computes heart-rate features.

**medparse is research and engineering software, not a medical device.** It does not diagnose, treat, or make clinical decisions. Extracted fields can be wrong. Review them before any use. Run it locally. Do not send protected health information to a third-party model. Every chart in this repository is synthetic.

Author: Rakesh Pai.


![medparse demo: a synthetic lab PDF parsed into a validated FHIR bundle, then loaded into CSV and DuckDB tables](assets/demo.gif)

The demo uses the bundled synthetic lab report. It parses the PDF into a validated FHIR bundle, then runs `medparse analyze` to write CSV and DuckDB tables. Try the same steps in the browser with the [quickstart notebook](https://github.com/developer-rpai/medparse/blob/main/notebooks/quickstart.ipynb).

## Build your own lab adapter

Want to support another lab layout? Start from [templates/custom_lab_parser_template.py](https://github.com/developer-rpai/medparse/blob/main/templates/custom_lab_parser_template.py). It rewrites a different layout into the one medparse reads, then calls `medparse.parse_text`. [CONTRIBUTING.md](https://github.com/developer-rpai/medparse/blob/main/CONTRIBUTING.md) walks through a fork, the tests, and a pull request in under 15 minutes.

## What you get in v0.1

| Stage | What it does |
| --- | --- |
| Ingest | Digital PDFs (text layer), scanned PDFs, PNG, JPG, TIFF, including multi-page TIFF. |
| OCR | Tesseract through a pluggable `OCREngine`. Optional docTR and PaddleOCR adapters (`medparse[doctr]`, `medparse[paddle]`) register on import and load their libraries only when selected. |
| Extract | Offline rules and a small dictionary. Optional OpenAI-compatible or Ollama extractor with JSON Schema output and confidence scores. |
| Normalize | Starter LOINC and RxNorm tables, UCUM tags, pint conversions, SI companions for common chemistry. |
| Export | FHIR R4-shaped Bundle validated with `fhir.resources` R4B, plus a flat JSON schema. |
| Read | Markdown and HTML summaries: problems, medications, flagged labs, timeline. |
| Analyze | Pandas frames, DuckDB, abnormal-flag and trend charts. |
| ECG | Experimental printout digitizer, plus CSV and WFDB loaders, HR / RR / HRV / QRS features. |
| Scale | Optional Spark `mapInPandas` helper that does not import PySpark at import time. |
| UI | Optional local browser UI (`medparse ui`) for synthetic samples and files on this machine. |

## What models and engines it uses

medparse does not use an image-generation model, and it has no diagnostic model. Here is what runs at each step:

| Input or step | What runs |
| --- | --- |
| Digital PDFs | The embedded text layer is read directly with `pypdf`. No OCR is needed. |
| Scanned PDFs and page images (PNG, JPG, TIFF) | Tesseract OCR by default, called through `pytesseract`. Optional extras register docTR (`medparse[doctr]`) and PaddleOCR (`medparse[paddle]`). Those libraries are not imported unless you select them, and their model weights are not vendored. |
| Structured extraction | Offline regular expressions and rules, plus starter LOINC and RxNorm dictionaries, by default. Everything runs locally. |
| Optional LLM extraction | `medparse[llm]` adds an extractor that works with Ollama or OpenAI-compatible text endpoints and asks for JSON Schema output. It reads the text that came from the PDF or from OCR. It is not a vision model. |
| ECG printout images | Classical image processing traces the waveform, then a Pan-Tompkins-style QRS detector finds beats. NeuroKit2 can be used instead with `medparse[ecg]`. This is experimental. It is not a trained vision model and not a diagnostic model. |

## Architecture

```mermaid
flowchart LR
  src["PDF, PNG, JPG, TIFF"] --> ingest["Ingest"]
  ingest --> text["Text layer"]
  ingest --> ocr["OCR engine"]
  text --> clean["Layout cleanup"]
  ocr --> clean
  clean --> rules["Rules extractor"]
  clean --> llm["LLM extractor, optional"]
  rules --> norm["LOINC, RxNorm, units"]
  llm --> norm
  norm --> doc["ParsedDocument"]
  doc --> fhir["FHIR Bundle"]
  doc --> flat["Flat JSON"]
  doc --> summary["Markdown and HTML"]
  doc --> tables["Pandas and DuckDB"]
  ecg["ECG image, CSV, or WFDB"] --> feat["HR, RR, HRV, QRS"]
  feat --> ml["CSV and Parquet"]
```

Provenance (page, bounding box, snippet, confidence) is stored on each extracted field and copied onto a FHIR extension, `urn:medparse:fhir:source-provenance`.

## Quickstart

### 1. Install system packages

OCR needs Tesseract, and scanned PDFs need Poppler:

```bash
# Debian / Ubuntu
sudo apt-get install tesseract-ocr tesseract-ocr-eng poppler-utils
```

```bash
# macOS
brew install tesseract poppler
```

### 2. Install medparse from PyPI

```bash
python -m venv .venv
source .venv/bin/activate
pip install medparse
```

To get the optional pieces too:

```bash
pip install "medparse[app,ecg,llm]"
```

### 3. Make the sample documents

The PyPI package does not include the `samples/` folder, so generate the synthetic cohort first. The same seed always writes the same files:

```bash
medparse generate --out samples --seed 7
```

### 4. Parse a digital PDF and a scanned image

```bash
# Digital PDF: read from the text layer, exported as FHIR
medparse parse samples/digital/amara_shah_lab_2026-02-11.pdf --format fhir --out amara.fhir.json

# Scanned PNG: read with Tesseract OCR, exported as a Markdown summary
medparse parse samples/scans/amara_shah_discharge_2026-02-14.png --format md

# The same scan as FHIR
medparse parse samples/scans/amara_shah_discharge_2026-02-14.png --format fhir --out amara_scan.fhir.json
```

Leave out `--out` to print the result to the terminal. `--format` can be `fhir`, `json`, `md`, or `html`.

### 5. Analyze, read an ECG, and run the benchmark

```bash
medparse analyze samples/digital --out medparse-out
medparse ecg samples/ecg/jonah_ellis_ecg_2026-03-01.csv --out medparse-out/ecg
medparse benchmark samples
```

`analyze` writes tables and charts to `medparse-out`. `ecg` also accepts a printout image, for example `samples/ecg/jonah_ellis_ecg_2026-03-01.png`. `benchmark` scores the parsed fields against the generated ground truth.

### Python

```python
import medparse

doc = medparse.parse("samples/digital/amara_shah_lab_2026-02-11.pdf")
doc.to_fhir()      # validated Bundle
doc.to_json()      # flat record
doc.to_markdown()  # readable summary
```

Numeric dates such as `04/02/1978` are read month-first. The default `date_order` is `MDY`, so that string is April 2, 1978. Pass `date_order="DMY"` to `medparse.parse` (or `--date-order DMY` on the CLI) to read it as February 4, 1978. ISO dates (`1978-04-02`) are not reordered.

Medication lines keep the printed frequency. `daily`, `BID`, `TID`, `QHS`, and `q8h` also set `frequency_per_day` (1, 2, 3, 1, and 3). Any other frequency stays `None`.

### Review desk

Needs the `app` extra. No network calls, rules extractor only:

```bash
medparse-app
# http://127.0.0.1:8731
```

### Local web UI

Needs the `ui` extra. It runs locally on `127.0.0.1` and does not upload files anywhere. The page has no CDN assets, so it works offline. Parsing uses the rules extractor in this process. Uploads are written to a temporary file and deleted after the response.

```bash
pip install "medparse[ui]"
medparse ui
# http://127.0.0.1:8000
```

`--host` defaults to `127.0.0.1`. `--port` defaults to `8000`. `--no-browser` skips opening a tab. If you pass a host that is not a loopback address, the command warns that anyone who can reach that host can open files you parse. `pip install medparse` does not install this UI. `medparse ui` without the extra prints the install command and exits.

The page can generate a synthetic lab PDF, a scanned discharge PNG, and an ECG CSV or printout, or you can drop a local PDF, PNG, JPG, or ECG file. Date order is `MDY` or `DMY`. The OCR list shows which engines are installed. docTR and PaddleOCR, if you select them, still download their weights on first use, the same as the CLI. The ECG digitizer is experimental and is not a diagnostic tool.

## Extras

| Extra | Install | Adds |
| --- | --- | --- |
| `llm` | `medparse[llm]` | httpx client for OpenAI-compatible endpoints and Ollama |
| `ecg` | `medparse[ecg]` | neurokit2, SciPy, WFDB |
| `spark` | `medparse[spark]` | PySpark, imported only inside the example |
| `app` | `medparse[app]` | Streamlit and Plotly |
| `ui` | `medparse[ui]` | Local browser UI (`medparse ui`) on 127.0.0.1. No file upload off the machine. |
| `ml` | `medparse[ml]` | scikit-learn baseline notebook |
| `docs` | `medparse[docs]` | MkDocs Material |
| `dev` | `medparse[dev]` | pytest, coverage, ruff, httpx, scikit-learn |
| `doctr` | `medparse[doctr]` | docTR OCR engine (`ocr="doctr"`). python-doctr 1.2+ needs Python 3.11. Weights download on first use. |
| `paddle` | `medparse[paddle]` | PaddleOCR engine (`ocr="paddleocr"`). Install the CPU runtime first (see below). Weights download on first use. |

PaddleOCR does not install its runtime. On CPU:

```bash
python -m pip install paddlepaddle==3.2.0 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/
pip install "medparse[paddle]"
```

Then `medparse parse scan.png --ocr paddleocr`. docTR is `medparse parse scan.png --ocr doctr` after `pip install "medparse[doctr]"`. Neither extra is required for the default Tesseract install.

## Benchmark

Field-level micro precision and recall against sibling `*.gt.json` files. A field is the document type, the document time, patient name / birth date / sex / MRN, and, for each aligned observation, the value, the unit, and the flag. Medications score name and dose. Conditions score the problem string. Observations align on the LOINC canonical name. A value matches within `max(0.02, 1% of gold)`. Provenance boxes are not in this score.

Measured on the bundled corpus (`medparse benchmark samples`, seed 7), 2026-10-07:

| Suite | Documents | Precision | Recall | F1 | TP | FP | FN |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| digital | 18 | 1.000 | 1.000 | 1.000 | 586 | 0 | 0 |
| scans | 16 | 1.000 | 1.000 | 1.000 | 566 | 0 | 0 |
| noisy | 6 | 1.000 | 1.000 | 1.000 | 237 | 0 | 0 |
| ecg headers | 2 | 1.000 | 1.000 | 1.000 | 20 | 0 | 0 |
| overall | 42 | 1.000 | 1.000 | 1.000 | 1409 | 0 | 0 |

Read this table as a test of a known layout, not as accuracy on hospital charts. The generator prints DejaVu monospace pages, then the parser reads them. Clean PNGs and the noisy copies (skew, blur, noise, JPEG) are real OCR, and the cleanup was tuned on the errors that generator produces: `Sp02` for SpO2, a split `SYN- 10001`, and a decimal point read as `:.` or `).`. Handwriting, phone photos, and other hospitals' templates are out of scope for v0.1 and will score worse. The full report is `benchmarks/v0.1.json`.

The ECG rows above score the *header text* on the printout (name, date, rate printed on the page). Trace fidelity is a separate check: on the synthetic strip, the digitizer's correlation with the source signal is above 0.8 and the recovered heart rate is within 8 bpm. That module is experimental. See [docs/ecg.md](https://github.com/developer-rpai/medparse/blob/main/docs/ecg.md).

## What could come next

0.1.3 already includes optional docTR and PaddleOCR engines, a `MDY`/`DMY` date-order switch (default month-first), the short chemistry aliases, and a small medication frequency map. The items below are later possibilities. They are not in this release.

- **Handwriting.** medparse reads printed, print-like pages. A later version could try handwriting as its own experimental path, with a separate score that is not folded into the synthetic benchmark table.
- **DICOM metadata.** Study date, modality, and the patient module from a DICOM header. Not the pixels, and not a reading of the image.
- **De-identification.** An opt-in mode, tested only on synthetic stand-in tokens, and documented as incomplete. medparse does not scrub a real chart.
- **A wider medication dictionary.** `daily`, `BID`, `TID`, `QHS`, and `q8h` already become `frequency_per_day`. A later release could recognize more RxNorm ingredients. It would not invent dose-form codes.
- **OMOP export.** The tables this model already has: person, condition, drug exposure, and measurement.
- **Evaluations outside this repository.** A harness that can point at a folder of public or synthetic charts without copying them into git. A MIMIC-style note set, and a public ECG set such as PTB-XL for the waveform feature path (a file in, a feature table out), would be reported on their own. Those numbers stay separate from `benchmarks/v0.1.json` and from the printout digitizer.

medparse will not add a diagnostic model, an image-generation model, or a hosted service that accepts uploads of real charts.

## Terminology caveats

The LOINC and RxNorm files are starter dictionaries, not a terminology service.

- Bare `LDL` maps to **2089-1**, cholesterol in LDL by direct assay, not the calculated code 13457-7.
- `eGFR` maps to **98979-8**, the CKD-EPI 2021 creatinine equation.
- Reported lab values stay in the printed unit. `value_si` is an extra field. FHIR keeps the printed quantity and mentions the SI companion in a note.
- Medication timelines in the analytics layer are *mention dates* (the document's effective time), not order start and stop.

## ECG, briefly

`medparse ecg` accepts a printout image, a CSV (`signal_mv`, optional `# fs=`), or a WFDB header. Image digitizing assumes 25 mm/s and 10 mm/mV, estimates the grid from the red lines, and is marked `experimental: true`. QRS detection defaults to a small built-in Pan-Tompkins-style detector. `--method neurokit2` or `--method auto` uses NeuroKit2 when that extra is installed. Nothing in this module is a rhythm diagnosis. Helen Cho's synthetic strip has extra RR jitter so the feature table has an irregular example. That is not an atrial-fibrillation call.

## Optional LLM extractor

```bash
export MEDPARSE_LLM_API_KEY=...
medparse parse chart.pdf --extractor llm \
  --llm-base-url https://api.openai.com/v1 \
  --llm-model gpt-4o-mini
```

Ollama, on the machine that is already running it:

```python
from medparse.extract.llm import OllamaClient
from medparse import parse

doc = parse("chart.pdf", extractor="llm", llm_client=OllamaClient(model="llama3.1"))
```

The client posts `response_format` with the extractor's JSON Schema and retries once with `json_object` if the server rejects the schema. Confidence is whatever the model returns, clipped to 0-1. Do not point this at a service you are not allowed to send the document to.

## Spark

```python
from pyspark.sql import SparkSession
from medparse.spark import SPARK_DDL, parse_paths_pandas

spark = SparkSession.builder.getOrCreate()
paths = spark.createDataFrame([("/mnt/charts/a.pdf",)], ["path"])
parsed = paths.mapInPandas(parse_paths_pandas, schema=SPARK_DDL)
```

One bad file lands in the `error` column. The rest of the batch continues. Workers need Tesseract and Poppler if the files are scans. See [src/medparse/spark.py](https://github.com/developer-rpai/medparse/blob/main/src/medparse/spark.py).

## Docker

```bash
docker build -t medparse:0.1.6 .
docker run --rm -v "$PWD/samples:/data" medparse:0.1.6 parse /data/digital --format json --out /data/out
```

The image installs Tesseract, Poppler, and DejaVu, plus the `app`, `ecg`, `llm`, and `ui` extras. `medparse-app` is on `PATH` if you publish port 8731. `medparse ui` listens on port 8000. Publishing that port makes the page reachable beyond the container, which the command warns about when the bind address is not loopback.

## Development

```bash
git clone https://github.com/developer-rpai/medparse.git
cd medparse
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,app,ecg,llm,ml,docs,ui]"
ruff check src tests
ruff format src tests
pytest
mkdocs serve
```

A clone already has the synthetic cohort under `samples/`. Regenerate it any time with `medparse generate --out samples --seed 7`.

CI ([`.github/workflows/ci.yml`](https://github.com/developer-rpai/medparse/blob/main/.github/workflows/ci.yml)) lints and tests on Python 3.10 and 3.12. medparse is published on PyPI, so `pip install medparse` installs the latest release. The release workflow ([`.github/workflows/release.yml`](https://github.com/developer-rpai/medparse/blob/main/.github/workflows/release.yml)) builds the sdist and wheel and uploads them as workflow artifacts.

## Documentation

- [Scope of v0.1](https://github.com/developer-rpai/medparse/blob/main/SCOPE.md) and the [roadmap](https://github.com/developer-rpai/medparse/blob/main/ROADMAP.md), including good first issues
- [Contributing](https://github.com/developer-rpai/medparse/blob/main/CONTRIBUTING.md), [code of conduct](https://github.com/developer-rpai/medparse/blob/main/CODE_OF_CONDUCT.md), [security](https://github.com/developer-rpai/medparse/blob/main/SECURITY.md)
- [MkDocs sources in docs/](https://github.com/developer-rpai/medparse/tree/main/docs)
- [Quickstart notebook for Colab: notebooks/quickstart.ipynb](https://colab.research.google.com/github/developer-rpai/medparse/blob/main/notebooks/quickstart.ipynb)
- [Starter template for a custom lab adapter: templates/custom_lab_parser_template.py](https://github.com/developer-rpai/medparse/blob/main/templates/custom_lab_parser_template.py)
- [Notebook: notebooks/baseline_model.ipynb](https://github.com/developer-rpai/medparse/blob/main/notebooks/baseline_model.ipynb)
- [Script: examples/quickstart.py](https://github.com/developer-rpai/medparse/blob/main/examples/quickstart.py)

## License

[Apache-2.0](https://github.com/developer-rpai/medparse/blob/main/LICENSE). Copyright 2026 Rakesh Ramakrishna Pai.
