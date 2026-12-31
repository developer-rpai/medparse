# SPDX-License-Identifier: Apache-2.0
"""Run with a clean installed release candidate, outside the source tree."""

from pathlib import Path
from tempfile import TemporaryDirectory

from medparse import parse
from medparse.synthetic import _write_pdf

REPORT = """\
SYNTHETIC DOCUMENT - NOT REAL PHI - NOT FOR CLINICAL USE

LABORATORY REPORT

Patient: Sample, Fictional
Collected: 2026-02-11 07:40

Results
Hemoglobin   < 5.0 g/dL   12.0-15.5
Glucose      > 20 mg/dL   70-99
Hematocrit   40 %   36-46
"""


def main() -> None:
    with TemporaryDirectory() as directory:
        path = Path(directory) / "synthetic-comparators.pdf"
        _write_pdf(path, REPORT)
        document = parse(path, ocr="off")
        bundle = document.to_fhir()
    quantities = {
        entry["resource"]["code"]["text"]: entry["resource"]["valueQuantity"]
        for entry in bundle["entry"]
        if entry["resource"]["resourceType"] == "Observation"
    }
    assert len(document.observations) == len(quantities) == 3
    for name, value, unit, comparator in (
        ("Hemoglobin", 5.0, "g/dL", "<"),
        ("Glucose", 20.0, "mg/dL", ">"),
        ("Hematocrit", 40.0, "%", None),
    ):
        quantity = quantities[name]
        assert (quantity["value"], quantity["unit"], quantity.get("comparator")) == (
            value,
            unit,
            comparator,
        )
    print("Synthetic digital PDF: three comparator and exact-value checks passed")


if __name__ == "__main__":
    main()
