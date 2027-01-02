# SPDX-License-Identifier: Apache-2.0
"""Adapter for synthetic UK NHS-style lab reports.

NHS-style reports commonly print a colon after the analyte, SI units such
as ``g/L``, ``mmol/L`` and ``µmol/L``, the reference range in brackets, and
day-first dates. This adapter rewrites those result rows into the spaced
layout medparse already reads, then hands the cleaned text to
``medparse.parse_text`` with ``date_order="DMY"``.

Printed values and units are kept exactly as reported: a creatinine of
``80 µmol/L`` stays ``80`` in ``µmol/L`` (``umol/L`` is only the UCUM code
tagged alongside it). No unit conversion is applied to reported values.
The original printed row is restored into each observation's provenance
snippet after parsing, so the source line is not lost in the rewrite.

Run from the repository root after ``pip install -e .``:

    python templates/nhs_lab_adapter.py

Everything in the example below is synthetic.
"""

from __future__ import annotations

import json
import re

import medparse

# A synthetic NHS-style report: colon after the analyte, SI units, bracketed
# reference ranges, and day-first dates.
SAMPLE_REPORT = """\
SYNTHETIC DOCUMENT - NOT REAL PHI - NOT FOR CLINICAL USE

LABORATORY REPORT

Patient: Sample Person
DOB: 23/09/1985
Collected: 04/03/2026 08:15

Results
Haemoglobin: 121 g/L [115-165]
Glucose: 5.2 mmol/L [3.9-5.5]
Creatinine: 80 µmol/L [60-110]
"""

# One result row: "Name: value unit [range] optional-flag". A censored
# value keeps its comparator, attached ("<5.0") or spaced ("< 5.0").
ROW_RE = re.compile(
    r"^(?P<name>[A-Za-z][A-Za-z0-9 ()/-]*?):\s+"
    r"(?P<comparator><=|>=|<|>)?\s*"
    r"(?P<value>\d+(?:\.\d+)?)\s+"
    r"(?P<unit>\S+)\s+"
    r"\[(?P<range>[^\]]+)\]"
    r"(?:\s+(?P<flag>HH|LL|H|L|N))?\s*$"
)


def looks_like_nhs_layout(text: str) -> bool:
    """Return True if any line matches the layout this adapter handles."""

    return any(ROW_RE.match(line.strip()) for line in text.splitlines())


def rewrite_line(line: str) -> str:
    """Turn one NHS-style result row into the spaced layout medparse reads.

    Lines that are not result rows (headers, patient details) pass through.
    The value and unit are copied as printed, without conversion.
    """

    match = ROW_RE.match(line.strip())
    if not match:
        return line
    parts = [
        match.group("name"),
        f"{match.group('comparator') or ''}{match.group('value')}",
        match.group("unit"),
        match.group("range").replace(" ", ""),
    ]
    if match.group("flag"):
        parts.append(match.group("flag"))
    return "   ".join(parts)


def adapt(text: str) -> str:
    """Rewrite every line of an NHS-style report."""

    return "\n".join(rewrite_line(line) for line in text.splitlines())


def _original_rows(text: str) -> dict[str, str]:
    """Map each rewritten row (single-spaced, as parsed) to its printed row."""

    originals: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if ROW_RE.match(stripped):
            rewritten = " ".join(rewrite_line(stripped).split())
            originals[rewritten] = stripped
    return originals


def parse_nhs(text: str, date_order: str = "DMY") -> medparse.ParsedDocument:
    """Adapt the text if needed, then parse it with medparse.

    Dates default to day-first (``DMY``). Each adapted observation keeps
    the original printed row in its provenance snippet.
    """

    if not looks_like_nhs_layout(text):
        return medparse.parse_text(text, source_name="nhs_lab.txt", date_order=date_order)
    doc = medparse.parse_text(adapt(text), source_name="nhs_lab.txt", date_order=date_order)
    originals = _original_rows(text)
    observations = []
    for obs in doc.observations:
        original = originals.get(" ".join(obs.provenance.snippet.split()))
        if original is not None:
            obs = obs.model_copy(
                update={"provenance": obs.provenance.model_copy(update={"snippet": original})}
            )
        observations.append(obs)
    return doc.model_copy(update={"observations": observations})


def main() -> None:
    doc = parse_nhs(SAMPLE_REPORT)
    print("Before (NHS-style layout):")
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
