# SPDX-License-Identifier: Apache-2.0
"""Parse one bundled synthetic chart and print a short summary.

Run from the repository root after ``pip install -e .``:

    python examples/quickstart.py
"""

from __future__ import annotations

from pathlib import Path

import medparse


def main() -> None:
    root = Path(__file__).resolve().parents[1] / "samples" / "digital"
    charts = sorted(root.glob("*_lab_*.pdf"))
    if not charts:
        raise SystemExit("No samples found. Run: medparse generate --out samples")
    chart = charts[0]
    document = medparse.parse(chart)
    print(medparse.DISCLAIMER)
    print()
    print(f"{chart.name} -> {document.document_type} via {document.meta.get('ocr_engine') or 'text layer'}")
    print(document.to_markdown())


if __name__ == "__main__":
    main()
