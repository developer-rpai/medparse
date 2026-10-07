# medparse

medparse reads a clinical document on your machine and turns it into a FHIR bundle, a flat JSON record, a summary, and tables. Version 0.1 is a local toolkit for data engineers. It is not a medical device, and it does not diagnose.

The bundled charts are synthetic. They were drawn by `medparse generate` from an invented six-patient cohort at Riverside Synthetic Medical Center. Do not add real charts to this repository.

## Start here

- [Quickstart](quickstart.md) for the CLI and the Python API
- [Architecture](architecture.md) for the pipeline and the extension points
- [FHIR and flat JSON](fhir.md) for the records you can join
- [ECG](ecg.md) for the experimental digitizer and the waveform path
- [Benchmark](benchmark.md) for what the published precision and recall actually measure
- [Privacy](privacy.md) for how to keep documents on the machine that already has them

The repository README, `SCOPE.md`, and `ROADMAP.md` are the product contract. This site is the same contract, written as pages.
