# Quickstart

Install Tesseract and Poppler, then the package:

```bash
pip install -e ".[app,ecg,llm,ml]"
medparse generate --out samples
```

## Parse one file

```bash
medparse parse samples/digital/amara_shah_lab_2026-02-11.pdf --format fhir --out amara.fhir.json
medparse parse samples/scans/amara_shah_lab_2026-02-11.png --format html --out amara.html
```

`--format` is `fhir`, `json`, `md`, or `html`. `--ocr` is `auto` (default), `off`, `force`, or a registered engine name (`doctr`, `paddleocr` when those extras are installed). `--date-order` is `MDY` (default) or `DMY` for numeric dates such as `04/02/1978`. A directory is parsed file by file. One bad file is reported and the command exits non-zero after the rest finish.

```python
import medparse

document = medparse.parse("samples/digital/amara_shah_discharge_2026-02-14.pdf")
print(document.patient.display_name)
print(document.to_markdown())
document.save("amara.fhir.json", format="fhir")
```

`parse_text` skips ingest. Use it when you already have the page text.

## Analyze a folder

```bash
medparse analyze samples/digital --out medparse-out
```

That writes parquet tables (patients, observations, medications, conditions), a DuckDB file, three PNG charts, and a short cohort markdown file. Medication rows use the document date. They are mentions, not order intervals.

## ECG

```bash
medparse ecg samples/ecg/jonah_ellis_ecg_2026-03-01.csv --out medparse-out/ecg
medparse ecg samples/ecg/jonah_ellis_ecg_2026-03-01.png --method builtin --out medparse-out/ecg-image
```

The image path is experimental. The CSV path is the signal the printout was drawn from.

## Review desk

```bash
medparse-app
```

Opens Streamlit at <http://127.0.0.1:8731>. The page can generate a synthetic chart or open a bundled sample. It does not call an LLM.

## Local web UI

```bash
pip install "medparse[ui]"
medparse ui
```

Opens a browser on <http://127.0.0.1:8000>. The page stays on this machine and does not upload files. It can render a synthetic lab PDF, a scanned discharge PNG, and an ECG CSV or printout, or open a file you drop on it. `--no-browser` skips the tab. The ECG view is experimental and is not a diagnostic tool.

## LLM extractor

Leave this off unless you control the endpoint.

```python
from medparse.extract.llm import OllamaClient
import medparse

document = medparse.parse(
    "samples/digital/amara_shah_lab_2026-02-11.pdf",
    extractor="llm",
    llm_client=OllamaClient(model="llama3.1"),
)
```

`OpenAICompatibleClient` posts to `{base_url}/chat/completions` and reads `MEDPARSE_LLM_API_KEY` or `OPENAI_API_KEY`.
