# Benchmark

`medparse benchmark <dir>` pairs each `name.gt.json` with `name.pdf` or `name.png` in the same directory and scores the rules parser.

## Fields

Counted, micro-averaged:

- document type and effective time
- family name, given names, birth date, gender, MRN
- for each observation aligned on the LOINC canonical name: value, unit, flag
- for each medication: name and dose
- each condition string

A numeric value matches when the absolute difference is at most `max(0.02, 1% of the gold value)`. Units match on the UCUM code when both sides have one. Empty flags match. Provenance is not scored. The box checks live in the unit tests.

Gold is written by the generator from `src/medparse/data/cohort.json`. It is not the parser's own output saved to disk.

## v0.1 numbers

Command: `medparse benchmark samples` after `medparse generate --out samples --seed 7`. Date: 2026-10-07.

| Suite | Documents | Precision | Recall | F1 | TP | FP | FN |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| digital | 18 | 1.000 | 1.000 | 1.000 | 586 | 0 | 0 |
| scans | 16 | 1.000 | 1.000 | 1.000 | 566 | 0 | 0 |
| noisy | 6 | 1.000 | 1.000 | 1.000 | 237 | 0 | 0 |
| ecg | 2 | 1.000 | 1.000 | 1.000 | 20 | 0 | 0 |
| overall | 42 | 1.000 | 1.000 | 1.000 | 1409 | 0 | 0 |

`digital` is embedded PDF text. `scans` is a clean PNG of the same page, read by Tesseract. `noisy` adds skew, blur, noise, and JPEG compression to the first panel of each patient. `ecg` scores the header text on the printout image, not the waveform.

## What a perfect score means here

The pages use one template, one monospace face, and section titles the rules know. Cleanup repairs three OCR failures that showed up on this generator: `Sp02`, `SYN- 10001`, and decimals printed back as `13:.5` or `13).5`. After those repairs the synthetic corpus matches. A different hospital's template is a different test, and v0.1 does not include it.

Re-run the command and replace `benchmarks/v0.1.json` when you change the rules. Do not type the rates in by hand.
