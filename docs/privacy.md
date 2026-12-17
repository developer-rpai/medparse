# Privacy

medparse is meant to run where the documents already are.

- The rules extractor, the OCR engine, the FHIR builder, and the analytics code do not open a network connection.
- The Streamlit app binds to `127.0.0.1` and uses the rules extractor only.
- `medparse ui` binds to `127.0.0.1` by default, serves a page with no external assets, and parses in a temporary file that is deleted after the response. It uses the rules extractor only. It does not upload files. A non-loopback `--host` prints a warning.
- The LLM extractor sends page text to whatever base URL you configure. That is an export. Do not configure it for protected health information unless the endpoint is one you are allowed to use.
- Keys are read from `MEDPARSE_LLM_API_KEY` or `OPENAI_API_KEY`. Nothing is written back to the package.
- Synthetic pages carry the banner `SYNTHETIC DOCUMENT - NOT REAL PHI - NOT FOR CLINICAL USE`. When both phrases are present, the FHIR bundle is tagged `HTEST`.

There is no de-identification pass. Parsing a real chart leaves the names that were printed on it inside the JSON. Delete that output the way you would delete the source.

The examples, tests, notebook, and benchmark use the generator in `medparse.synthetic`. If you are evaluating on a public dataset, keep it outside the git tree and say which dataset in the report.
