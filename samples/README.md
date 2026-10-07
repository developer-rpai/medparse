# Synthetic samples

SYNTHETIC DOCUMENT - NOT REAL PHI - NOT FOR CLINICAL USE

These files were rendered by `medparse.synthetic.render_corpus`. They are
invented charts for tests, the CLI walkthrough, and the Streamlit demo.

| Folder | What it is |
| --- | --- |
| `digital/` | Text PDFs. Parsing uses the embedded text layer. |
| `scans/` | Clean PNG renders of the same text, for OCR. |
| `noisy/` | The same pages with skew, blur, noise, and JPEG compression. |
| `ecg/` | Synthetic ECG printouts plus the CSV waveform that was drawn. |

Each document has a sibling `*.gt.json` ground-truth file. Do not put real
patient files in this directory.
