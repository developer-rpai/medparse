# SPDX-License-Identifier: Apache-2.0
"""Starter template for a custom lab report adapter.

medparse reads a common table layout: analyte, value, unit, reference range,
and an optional flag, separated by spaces. Many regional lab reports print
the same data differently: a colon after the analyte, a unit in brackets, a
comma as the decimal separator, or day-first dates.

This template shows the adapter pattern. Rewrite the lines of your layout
into the layout medparse already understands, then hand the cleaned text to
``medparse.parse_text``. Normalization, LOINC mapping, and FHIR export then
work unchanged.

Run from the repository root after ``pip install -e .``:

    python templates/custom_lab_parser_template.py

To adapt it to a new layout:

1. Copy this file to a new name, for example ``nhs_lab_adapter.py``.
2. Change ``looks_like_custom_layout`` so it recognizes your layout.
3. Change ``rewrite_line`` so each result row becomes
   ``<analyte>  <value>  <unit>  <range>  <flag>``.
4. Add a synthetic fixture and a test under ``tests/``. Never use real
   patient documents.
5. Open a pull request. See CONTRIBUTING.md.

Everything in the example below is synthetic.
"""

from __future__ import annotations

import json
import re

import medparse

# A synthetic report in a "colon" layout: analyte, then a colon, value, unit,
# and the reference range in brackets. Dates are day-first.
SAMPLE_REPORT = """\
SYNTHETIC DOCUMENT - NOT REAL PHI - NOT FOR CLINICAL USE

LABORATORY REPORT

Patient: Sample Person
DOB: 23/09/1985
Collected: 14/03/2026 08:15

Results
Haemoglobin: 121 g/L [115-165]
Glucose: 5.2 mmol/L [3.9-5.5]
Creatinine: 80 umol/L [60-110]
HbA1c: 7.4 % [4.0-5.6] H
"""

# One result row: "Name: value unit [range] optional-flag"
ROW_RE = re.compile(
    r"^(?P<name>[A-Za-z][A-Za-z0-9 ()/-]*?):\s+"
    r"(?P<value>[<>]?\d+(?:[.,]\d+)?)\s+"
    r"(?P<unit>\S+)\s+"
    r"\[(?P<range>[^\]]+)\]"
    r"(?:\s+(?P<flag>HH|LL|H|L|N))?\s*$"
)


def looks_like_custom_layout(text: str) -> bool:
    """Return True if any line matches the layout this adapter handles."""

    return any(ROW_RE.match(line.strip()) for line in text.splitlines())


def rewrite_line(line: str) -> str:
    """Turn one custom result row into the spaced layout medparse reads.

    Lines that are not result rows (headers, patient details) pass through.
    """

    match = ROW_RE.match(line.strip())
    if not match:
        return line
    value = match.group("value").replace(",", ".")
    parts = [match.group("name"), value, match.group("unit"), match.group("range").replace(" ", "")]
    if match.group("flag"):
        parts.append(match.group("flag"))
    return "   ".join(parts)


def adapt(text: str) -> str:
    """Rewrite every line of a custom report."""

    return "\n".join(rewrite_line(line) for line in text.splitlines())


def parse_custom(text: str, date_order: str = "DMY") -> medparse.ParsedDocument:
    """Adapt the text if needed, then parse it with medparse."""

    cleaned = adapt(text) if looks_like_custom_layout(text) else text
    return medparse.parse_text(cleaned, source_name="custom_lab.txt", date_order=date_order)


def main() -> None:
    doc = parse_custom(SAMPLE_REPORT)
    print("Before (custom layout):")
    print(SAMPLE_REPORT)
    print("After (adapted for medparse):")
    print(adapt(SAMPLE_REPORT))
    print()
    print(doc.to_markdown())
    bundle = doc.to_fhir()
    print(f"FHIR {bundle['resourceType']} with {len(bundle['entry'])} entries")
    print(json.dumps(bundle["entry"][2]["resource"]["code"], indent=2))


if __name__ == "__main__":
    main()
