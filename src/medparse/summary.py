# SPDX-License-Identifier: Apache-2.0
"""Human-readable Markdown and HTML summaries."""

from __future__ import annotations

from jinja2 import Environment

from medparse.about import DISCLAIMER
from medparse.types import ParsedDocument

_TYPE_LABELS = {
    "lab_report": "Laboratory report",
    "discharge_summary": "Discharge summary",
    "medication_list": "Medication list",
    "ecg_printout": "ECG printout",
    "unknown": "Clinical document",
}

_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{{ title }}</title>
<style>
  :root {
    --paper: #f4f0e6;
    --ink: #1c2420;
    --muted: #5c675f;
    --card: #fffdf8;
    --line: #e3dccb;
    --teal: #0e6b66;
    --high: #8d2f2f;
    --low: #1e4d7b;
    --ok: #2c6e49;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; background: var(--paper); color: var(--ink);
    font: 16px/1.5 "Iowan Old Style", Palatino, Georgia, serif;
  }
  main { max-width: 880px; margin: 0 auto; padding: 32px 20px 64px; }
  header.banner {
    background: var(--ink); color: #f4f0e6; border-radius: 14px;
    padding: 18px 20px; margin-bottom: 18px;
  }
  header.banner p { margin: 6px 0 0; color: #d9d3c5; font-family: "Segoe UI", sans-serif; font-size: 13px; }
  h1 { font-size: 28px; line-height: 1.2; margin: 0; letter-spacing: -0.02em; }
  h2 { font-size: 14px; letter-spacing: 0.08em; text-transform: uppercase; color: var(--teal); margin: 28px 0 8px; }
  .meta { display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0; }
  .chip {
    background: var(--card); border: 1px solid var(--line); border-radius: 999px;
    padding: 4px 10px; font-family: "Segoe UI", sans-serif; font-size: 13px;
  }
  table { width: 100%; border-collapse: collapse; background: var(--card); border-radius: 12px; overflow: hidden; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--line); font-variant-numeric: tabular-nums; }
  th { font-family: "Segoe UI", sans-serif; font-size: 12px; letter-spacing: 0.04em; text-transform: uppercase; color: var(--muted); }
  .flag { font-family: "Segoe UI", sans-serif; font-weight: 700; font-size: 12px; }
  .flag.H, .flag.HH { color: var(--high); }
  .flag.L, .flag.LL { color: var(--low); }
  .flag.N { color: var(--ok); }
  ul { margin: 0; padding-left: 18px; }
  .note, .warn { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px; }
  .warn { border-color: #e2c2a4; }
  footer { margin-top: 28px; color: var(--muted); font-family: "Segoe UI", sans-serif; font-size: 12px; }
</style>
</head>
<body>
<main>
  <header class="banner">
    <h1>{{ patient_name }}</h1>
    <p>{{ disclaimer }}</p>
  </header>
  <div class="meta">
    <span class="chip">{{ document_type }}</span>
    <span class="chip">MRN {{ mrn }}</span>
    <span class="chip">DOB {{ birth_date }}</span>
    <span class="chip">{{ gender }}</span>
    <span class="chip">{{ effective }}</span>
    <span class="chip">{{ extractor }} · confidence {{ confidence }}</span>
  </div>
  {% if conditions %}
  <h2>Problems</h2>
  <ul>{% for item in conditions %}<li>{{ item }}</li>{% endfor %}</ul>
  {% endif %}
  {% if medications %}
  <h2>Medications</h2>
  <ul>{% for item in medications %}<li>{{ item }}</li>{% endfor %}</ul>
  {% endif %}
  {% if labs %}
  <h2>Labs</h2>
  <table>
    <thead><tr><th>Analyte</th><th>Result</th><th>Unit</th><th>Reference</th><th>Flag</th><th>LOINC</th></tr></thead>
    <tbody>
    {% for row in labs %}
      <tr>
        <td>{{ row.name }}</td>
        <td>{{ row.value }}</td>
        <td>{{ row.unit }}</td>
        <td>{{ row.reference }}</td>
        <td class="flag {{ row.flag }}">{{ row.flag }}</td>
        <td>{{ row.loinc }}</td>
      </tr>
    {% endfor %}
    </tbody>
  </table>
  {% endif %}
  {% if vitals %}
  <h2>Vitals</h2>
  <table>
    <thead><tr><th>Vital</th><th>Result</th><th>Unit</th><th>LOINC</th></tr></thead>
    <tbody>
    {% for row in vitals %}
      <tr><td>{{ row.name }}</td><td>{{ row.value }}</td><td>{{ row.unit }}</td><td>{{ row.loinc }}</td></tr>
    {% endfor %}
    </tbody>
  </table>
  {% endif %}
  {% if timeline %}
  <h2>Timeline</h2>
  <ul>{% for item in timeline %}<li>{{ item }}</li>{% endfor %}</ul>
  {% endif %}
  {% if note %}
  <h2>Notes</h2>
  <div class="note">{{ note }}</div>
  {% endif %}
  {% if warnings %}
  <h2>Extractor warnings</h2>
  <div class="warn"><ul>{% for item in warnings %}<li>{{ item }}</li>{% endfor %}</ul></div>
  {% endif %}
  <footer>
    Source {{ source }}. Page text is kept on the flat JSON export for audit.
    Bounding boxes, when OCR produced them, are on each field's provenance and on the FHIR extension
    urn:medparse:fhir:source-provenance.
  </footer>
</main>
</body>
</html>
"""


def to_markdown(doc: ParsedDocument) -> str:
    ctx = _context(doc)
    lines = [
        f"# {ctx['patient_name']}",
        "",
        f"> {DISCLAIMER}",
        "",
        f"- **Document:** {ctx['document_type']}",
        f"- **MRN:** {ctx['mrn']}",
        f"- **DOB:** {ctx['birth_date']}",
        f"- **Sex:** {ctx['gender']}",
        f"- **When:** {ctx['effective']}",
        f"- **Extractor:** {ctx['extractor']} (mean confidence {ctx['confidence']})",
        f"- **Source:** `{ctx['source']}`",
        "",
    ]
    if ctx["conditions"]:
        lines += ["## Problems", ""]
        lines += [f"- {item}" for item in ctx["conditions"]]
        lines.append("")
    if ctx["medications"]:
        lines += ["## Medications", ""]
        lines += [f"- {item}" for item in ctx["medications"]]
        lines.append("")
    if ctx["labs"]:
        lines += [
            "## Labs",
            "",
            "| Analyte | Result | Unit | Reference | Flag | LOINC |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for row in ctx["labs"]:
            lines.append(
                "| {name} | {value} | {unit} | {reference} | {flag} | {loinc} |".format(
                    name=_md(row["name"]),
                    value=_md(row["value"]),
                    unit=_md(row["unit"]),
                    reference=_md(row["reference"]),
                    flag=_md(row["flag"]),
                    loinc=_md(row["loinc"]),
                )
            )
        lines.append("")
    if ctx["vitals"]:
        lines += ["## Vitals", "", "| Vital | Result | Unit | LOINC |", "| --- | --- | --- | --- |"]
        for row in ctx["vitals"]:
            lines.append(
                f"| {_md(row['name'])} | {_md(row['value'])} | {_md(row['unit'])} | {_md(row['loinc'])} |"
            )
        lines.append("")
    if ctx["timeline"]:
        lines += ["## Timeline", ""]
        lines += [f"- {item}" for item in ctx["timeline"]]
        lines.append("")
    if ctx["note"]:
        lines += ["## Notes", "", ctx["note"], ""]
    if ctx["warnings"]:
        lines += ["## Extractor warnings", ""]
        lines += [f"- {item}" for item in ctx["warnings"]]
        lines.append("")
    lines.append(
        "_Review every value against the source page before using it. This summary is an extraction aid._"
    )
    lines.append("")
    return "\n".join(lines)


def to_html(doc: ParsedDocument) -> str:
    env = Environment(autoescape=True)
    template = env.from_string(_HTML)
    return template.render(**_context(doc))


def _context(doc: ParsedDocument) -> dict:
    labs = []
    vitals = []
    timeline = []
    when = doc.effective or "undated"
    for obs in doc.observations:
        row = {
            "name": obs.name,
            "value": _format_number(obs.value) if obs.value is not None else "",
            "unit": obs.unit or "",
            "reference": _reference(obs.reference_low, obs.reference_high),
            "flag": obs.flag or "",
            "loinc": obs.loinc or "",
        }
        if obs.category == "vital-signs":
            vitals.append(row)
        else:
            labs.append(row)
        stamp = obs.effective or when
        flag = f" ({obs.flag})" if obs.flag and obs.flag != "N" else ""
        timeline.append(f"{stamp} · {obs.name} {row['value']} {row['unit']}{flag}".strip())
    for med in doc.medications:
        timeline.append(f"{when} · Medication mentioned: {_med_line(med)}")
    for condition in doc.conditions:
        timeline.append(f"{when} · Problem: {condition.text}")
    confidences = [doc.patient.confidence]
    confidences += [item.confidence for item in doc.observations]
    confidences += [item.confidence for item in doc.medications]
    confidences += [item.confidence for item in doc.conditions]
    confidences = [value for value in confidences if value]
    mean = sum(confidences) / len(confidences) if confidences else 0.0
    return {
        "title": f"{doc.patient.display_name} · medparse",
        "disclaimer": DISCLAIMER,
        "patient_name": doc.patient.display_name,
        "mrn": doc.patient.mrn or "unknown",
        "birth_date": doc.patient.birth_date or "unknown",
        "gender": doc.patient.gender,
        "document_type": _TYPE_LABELS.get(doc.document_type, doc.document_type),
        "effective": doc.effective or "undated",
        "extractor": doc.extractor,
        "confidence": f"{mean:.2f}",
        "source": doc.source_path,
        "conditions": [item.text for item in doc.conditions],
        "medications": [_med_line(item) for item in doc.medications],
        "labs": labs,
        "vitals": vitals,
        "timeline": timeline,
        "note": doc.note,
        "warnings": list(doc.warnings),
    }


def _med_line(med) -> str:
    dose = _format_number(med.dose) if med.dose is not None else ""
    parts = [med.name, dose, med.dose_unit or "", med.route or "", med.frequency or ""]
    return " ".join(part for part in parts if part)


def _reference(low: float | None, high: float | None) -> str:
    if low is not None and high is not None:
        return f"{_format_number(low)}-{_format_number(high)}"
    if high is not None:
        return f"<{_format_number(high)}"
    if low is not None:
        return f">{_format_number(low)}"
    return ""


def _format_number(value: float | None) -> str:
    if value is None:
        return ""
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.4f}".rstrip("0").rstrip(".")


def _md(value: str) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")
