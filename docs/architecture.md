# Architecture

```mermaid
flowchart LR
  src["PDF or image"] --> ingest["Ingest"]
  ingest --> text["Text layer"]
  ingest --> ocr["OCR engine"]
  text --> clean["Layout cleanup"]
  ocr --> clean
  clean --> extract["Extractor"]
  extract --> norm["Normalize"]
  norm --> doc["ParsedDocument"]
  doc --> fhir["FHIR"]
  doc --> flat["Flat JSON"]
  doc --> summary["Markdown and HTML"]
  doc --> analytics["Frames and DuckDB"]
```

## Ingest

`medparse.ingest.ingest` hashes the file, rejects empty files and files over 25 MB, and refuses CSV or WFDB headers with a pointer to `medparse ecg`.

Digital PDFs use `pdftotext -layout`, then pypdf if Poppler is missing or returns nothing. `ocr="auto"` OCRs a PDF only when a page has fewer than 40 alphanumeric characters. Images always OCR unless `ocr="off"`. Scanned PDFs are rasterized with `pdftoppm` at 200 DPI.

## OCR

`OCREngine.recognize(image)` returns text plus word boxes. `register_engine(name, factory)` adds an engine. The default name is `tesseract`, PSM 6. `doctr` and `paddleocr` are registered by their modules, which import those libraries only inside `recognize`. Word boxes are grouped into lines, de-hyphenated, and repaired for the OCR mistakes this corpus actually produces (split identifiers, broken decimals, `10*3/uL`, `mmHg`).

## Extract

`RulesExtractor` is the default. It walks section headers (`Results`, `Vitals`, `Medications`, `Problems`, `Hospital course`) and applies line patterns. The document title `MEDICATION LIST` sets the document type and is not itself a section header, so the demographics above the list are not swallowed.

`LLMExtractor` asks for the same payload shape with a JSON Schema. A caller can pass any client with `complete(messages, schema) -> str`.

Both paths produce an `Extraction`. `normalize_document` then maps names, tags units, infers a flag from the reference range when the page did not print one, and dedupes.

## Records

`ParsedDocument` is the object `parse` returns. `to_json`, `to_fhir`, `to_markdown`, `to_html`, and `save` are the stable methods. `meta` records the medparse version, the OCR engine, and the disclaimer string.

A page that contains both `SYNTHETIC DOCUMENT` and `NOT REAL PHI` sets `synthetic_banner`. The FHIR export then adds `meta.security` code `HTEST`.
