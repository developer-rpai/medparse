# SPDX-License-Identifier: Apache-2.0
"""Render synthetic clinical documents and their ground-truth JSON.

Every page carries a banner that it is not real PHI. Nothing here is a patient.
The same structured cohort feeds the text, so the benchmark is a closed test of
the parser against a known layout, not a claim about hospital scanners in general.
"""

from __future__ import annotations

import io
import json
import textwrap
from importlib.resources import files
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from medparse.about import FACILITY, SYNTHETIC_BANNER
from medparse.ecg.render import render_printout, synthesize_ecg
from medparse.ecg.waveform import save_csv
from medparse.normalize.loinc import lookup_loinc
from medparse.normalize.units import infer_flag

_DOC_TITLES = {
    "lab_report": "LABORATORY REPORT",
    "discharge_summary": "DISCHARGE SUMMARY",
    "medication_list": "MEDICATION LIST",
    "ecg_printout": "ELECTROCARDIOGRAM",
}


def load_cohort() -> dict[str, Any]:
    raw = files("medparse").joinpath("data/cohort.json").read_text(encoding="utf-8")
    return json.loads(raw)


def render_demo(out_dir: str | Path, *, seed: int = 7) -> dict[str, Path]:
    """Write a small synthetic set with the same renderer as :func:`render_corpus`.

    The four files are one lab PDF, one scanned discharge PNG, one ECG CSV, and
    the printout drawn from that CSV. They come from the bundled cohort. They
    are invented charts, not patients.
    """

    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    patients = load_cohort()["patients"]
    lab_person = next(person for person in patients if person.get("panels"))
    discharge_person = next(person for person in patients if person.get("discharge") and person.get("panels"))
    ecg_person = next(person for person in patients if person.get("ecg"))

    panel = lab_person["panels"][0]
    lab_text, _gold = _lab_document(lab_person, panel)
    lab_pdf = root / f"{_stem(lab_person, 'lab', panel['date'])}.pdf"
    _write_pdf(lab_pdf, lab_text)

    discharge = discharge_person["discharge"]
    discharge_text, _gold = _discharge_document(
        discharge_person,
        discharge_person["panels"][-1],
        discharge,
    )
    discharge_png = root / f"{_stem(discharge_person, 'discharge', discharge['date'])}.png"
    _write_png(discharge_png, discharge_text, noisy=False, seed=seed)

    ecg_paths = _write_ecg(root, ecg_person, ecg_person["ecg"])
    ecg_csv = next(path for path in ecg_paths if path.suffix == ".csv")
    ecg_png = next(path for path in ecg_paths if path.suffix == ".png" and path.parent.name == "ecg")
    return {
        "lab_pdf": lab_pdf,
        "discharge_png": discharge_png,
        "ecg_csv": ecg_csv,
        "ecg_printout": ecg_png,
    }


def render_corpus(
    out_dir: str | Path,
    *,
    noisy: bool = True,
    seed: int = 7,
) -> list[Path]:
    """Write digital PDFs, clean PNGs, optional noisy scans, ECG strips, and ``*.gt.json``."""

    root = Path(out_dir)
    for name in ("digital", "scans", "noisy", "ecg"):
        (root / name).mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    cohort = load_cohort()
    for person in cohort["patients"]:
        written.extend(_render_person(root, person, noisy=noisy, seed=seed))
    manifest = {
        "synthetic": True,
        "banner": SYNTHETIC_BANNER,
        "files": [str(path.relative_to(root)) for path in written],
    }
    manifest_path = root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    readme = root / "README.md"
    readme.write_text(_samples_readme(), encoding="utf-8")
    written.extend([manifest_path, readme])
    return written


def _render_person(root: Path, person: dict[str, Any], *, noisy: bool, seed: int) -> list[Path]:
    written: list[Path] = []
    panels = person.get("panels", [])
    for index, panel in enumerate(panels):
        text, gold = _lab_document(person, panel)
        written.extend(
            _write_text_document(
                root,
                _stem(person, "lab", panel["date"]),
                text,
                gold,
                noisy=noisy and index == 0,
                seed=seed + index,
            )
        )
    if person.get("discharge") and panels:
        text, gold = _discharge_document(person, panels[-1], person["discharge"])
        written.extend(
            _write_text_document(
                root,
                _stem(person, "discharge", person["discharge"]["date"]),
                text,
                gold,
                noisy=False,
                seed=seed,
            )
        )
    if person.get("medication_list"):
        text, gold = _med_list_document(person, person["medication_list"]["date"])
        written.extend(
            _write_text_document(
                root,
                _stem(person, "meds", person["medication_list"]["date"]),
                text,
                gold,
                noisy=False,
                seed=seed,
            )
        )
    if person.get("ecg"):
        written.extend(_write_ecg(root, person, person["ecg"]))
    return written


def _write_text_document(
    root: Path,
    stem: str,
    text: str,
    gold: dict[str, Any],
    *,
    noisy: bool,
    seed: int,
) -> list[Path]:
    pdf = root / "digital" / f"{stem}.pdf"
    png = root / "scans" / f"{stem}.png"
    _write_pdf(pdf, text)
    _write_png(png, text, noisy=False, seed=seed)
    gold_pdf = root / "digital" / f"{stem}.gt.json"
    gold_png = root / "scans" / f"{stem}.gt.json"
    _dump(gold_pdf, gold)
    _dump(gold_png, gold)
    written = [pdf, png, gold_pdf, gold_png]
    if noisy:
        noisy_png = root / "noisy" / f"{stem}.png"
        _write_png(noisy_png, text, noisy=True, seed=seed)
        noisy_gold = root / "noisy" / f"{stem}.gt.json"
        _dump(noisy_gold, gold)
        written.extend([noisy_png, noisy_gold])
    return written


def _write_ecg(root: Path, person: dict[str, Any], spec: dict[str, Any]) -> list[Path]:
    stem = _stem(person, "ecg", spec["date"])
    fs = 250
    signal = synthesize_ecg(
        fs=fs,
        duration_s=float(spec.get("duration_s", 10)),
        hr_bpm=float(spec["hr_bpm"]),
        jitter_s=float(spec.get("jitter_s", 0.01)),
        seed=int(spec.get("seed", 0)),
    )
    header = _header_lines(person, "ecg_printout", spec["date"], when_label="Study Date")
    header.append(f"Heart Rate: {int(spec['hr_bpm'])} bpm")
    text = "\n".join(header)
    png = root / "ecg" / f"{stem}.png"
    csv_path = root / "ecg" / f"{stem}.csv"
    pdf = root / "digital" / f"{stem}.pdf"
    png.parent.mkdir(parents=True, exist_ok=True)
    pdf.parent.mkdir(parents=True, exist_ok=True)
    render_printout(png, signal, fs=fs, header_lines=header, px_per_mm=10)
    save_csv(csv_path, signal, fs)
    _write_pdf(pdf, text)
    gold = _base_gold(person, "ecg_printout", spec["date"][:10])
    gold["observations"] = [_obs("Heart rate", float(spec["hr_bpm"]), "bpm", None, None, "vital-signs")]
    _dump(root / "ecg" / f"{stem}.gt.json", gold)
    _dump(root / "digital" / f"{stem}.gt.json", gold)
    return [png, csv_path, pdf, root / "ecg" / f"{stem}.gt.json", root / "digital" / f"{stem}.gt.json"]


def _lab_document(person: dict[str, Any], panel: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    lines = _header_lines(person, "lab_report", panel["date"], when_label="Collected")
    lines += ["", "Results"]
    observations = []
    for row in panel["labs"]:
        label, value, unit, low, high = row
        lines.append(_lab_line(label, value, unit, low, high))
        observations.append(_obs(label, value, unit, low, high, "laboratory"))
    if panel.get("vitals"):
        lines += ["", "Vitals"]
        vital_lines, vital_obs = _vital_block(panel["vitals"])
        lines.extend(vital_lines)
        observations.extend(vital_obs)
    gold = _base_gold(person, "lab_report", _iso(panel["date"]))
    gold["observations"] = observations
    return "\n".join(lines), gold


def _discharge_document(
    person: dict[str, Any], panel: dict[str, Any], discharge: dict[str, Any]
) -> tuple[str, dict[str, Any]]:
    lines = _header_lines(person, "discharge_summary", discharge["date"], when_label="Discharged")
    lines += ["", "Problems"]
    for condition in person["conditions"]:
        lines.append(f"- {condition}")
    lines += ["", "Medications"]
    for med in person["medications"]:
        lines.append("- " + _med_line(med))
    observations = []
    if panel.get("vitals"):
        lines += ["", "Vitals"]
        vital_lines, vital_obs = _vital_block(panel["vitals"])
        lines.extend(vital_lines)
        observations.extend(vital_obs)
    wanted = set(discharge.get("lab_labels") or [])
    chosen = [row for row in panel["labs"] if row[0] in wanted]
    if chosen:
        lines += ["", "Results"]
        for row in chosen:
            label, value, unit, low, high = row
            lines.append(_lab_line(label, value, unit, low, high))
            observations.append(_obs(label, value, unit, low, high, "laboratory"))
    lines += ["", "Hospital course"]
    lines.extend(textwrap.wrap(discharge["course"], width=78))
    gold = _base_gold(person, "discharge_summary", discharge["date"][:10])
    gold["observations"] = observations
    gold["medications"] = [_med_gold(med) for med in person["medications"]]
    gold["conditions"] = list(person["conditions"])
    gold["note"] = discharge["course"]
    return "\n".join(lines), gold


def _med_list_document(person: dict[str, Any], when: str) -> tuple[str, dict[str, Any]]:
    lines = _header_lines(person, "medication_list", when, when_label="Date")
    lines += ["", "Problems"]
    for condition in person["conditions"]:
        lines.append(f"- {condition}")
    lines += ["", "Medications"]
    for med in person["medications"]:
        lines.append("- " + _med_line(med))
    gold = _base_gold(person, "medication_list", when[:10])
    gold["medications"] = [_med_gold(med) for med in person["medications"]]
    gold["conditions"] = list(person["conditions"])
    return "\n".join(lines), gold


def _header_lines(person: dict[str, Any], kind: str, when: str, *, when_label: str) -> list[str]:
    sex = "F" if person["gender"] == "female" else "M" if person["gender"] == "male" else "U"
    printed_when = when.replace("T", " ")[:16]
    return [
        FACILITY,
        SYNTHETIC_BANNER,
        "",
        _DOC_TITLES[kind],
        "",
        f"Patient: {person['given']} {person['family']}",
        f"DOB: {person['birth_date']}",
        f"MRN: {person['mrn']}",
        f"Sex: {sex}",
        f"{when_label}: {printed_when}",
    ]


def _base_gold(person: dict[str, Any], document_type: str, effective: str) -> dict[str, Any]:
    return {
        "document_type": document_type,
        "effective": effective if "T" in effective else effective[:10],
        "patient": {
            "family": person["family"],
            "given": [person["given"]],
            "birth_date": person["birth_date"],
            "gender": person["gender"],
            "mrn": person["mrn"],
        },
        "observations": [],
        "medications": [],
        "conditions": [],
    }


def _obs(label: str, value: float, unit: str, low, high, category: str) -> dict[str, Any]:
    mapped = lookup_loinc(str(label), fuzzy=False)
    name = mapped["canonical"] if mapped else str(label)
    low_f = None if low is None else float(low)
    high_f = None if high is None else float(high)
    return {
        "name": name,
        "value": float(value),
        "unit": unit,
        "flag": infer_flag(float(value), low_f, high_f),
        "category": category,
    }


def _lab_line(label: str, value: float, unit: str, low, high) -> str:
    low_f = None if low is None else float(low)
    high_f = None if high is None else float(high)
    if low_f is None and high_f is not None:
        range_text = f"<{_num(high_f)}"
    elif high_f is None and low_f is not None:
        range_text = f">{_num(low_f)}"
    else:
        range_text = f"{_num(low_f)}-{_num(high_f)}"
    flag = infer_flag(float(value), low_f, high_f)
    flag_text = "" if flag in {"", "N"} else flag
    return f"{label:<16}{_num(float(value)):<8}{unit:<18}{range_text:<12}{flag_text}".rstrip()


def _vital_block(vitals: dict[str, Any]) -> tuple[list[str], list[dict[str, Any]]]:
    lines = [
        f"BP: {int(vitals['systolic'])}/{int(vitals['diastolic'])} mmHg",
        f"Heart Rate: {int(vitals['heart_rate'])} bpm",
        f"Temperature: {_num(float(vitals['temperature_f']))} F",
        f"SpO2: {int(vitals['spo2'])} %",
        f"Respiratory Rate: {int(vitals['resp_rate'])} /min",
    ]
    observations = [
        _obs("Systolic blood pressure", vitals["systolic"], "mmHg", None, None, "vital-signs"),
        _obs("Diastolic blood pressure", vitals["diastolic"], "mmHg", None, None, "vital-signs"),
        _obs("Heart rate", vitals["heart_rate"], "bpm", None, None, "vital-signs"),
        _obs("Body temperature", vitals["temperature_f"], "F", None, None, "vital-signs"),
        _obs("Oxygen saturation", vitals["spo2"], "%", None, None, "vital-signs"),
        _obs("Respiratory rate", vitals["resp_rate"], "/min", None, None, "vital-signs"),
    ]
    for item in observations:
        item["flag"] = ""
    return lines, observations


def _med_line(med: dict[str, Any]) -> str:
    return f"{med['name']} {_num(float(med['dose']))} {med['unit']} {med['route']} {med['frequency']}"


def _med_gold(med: dict[str, Any]) -> dict[str, Any]:
    return {"name": med["name"], "dose": float(med["dose"])}


def _stem(person: dict[str, Any], kind: str, when: str) -> str:
    day = when[:10]
    return f"{person['given'].lower()}_{person['family'].lower()}_{kind}_{day}"


def _iso(value: str) -> str:
    if "T" in value:
        text = value.replace("T", " ")[:16]
        return text.replace(" ", "T") + ":00" if len(text) == 16 else value
    return value[:10]


def _num(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.4f}".rstrip("0").rstrip(".")


def _dump(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _font(size: int) -> ImageFont.ImageFont:
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    ):
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default()


def _write_png(path: Path, text: str, *, noisy: bool, seed: int) -> None:
    lines = text.splitlines() or [""]
    font = _font(26)
    line_h = 36
    margin = 48
    width = 1500
    height = margin * 2 + line_h * len(lines)
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    for index, line in enumerate(lines):
        draw.text((margin, margin + index * line_h), line, fill=(10, 10, 10), font=font)
    if noisy:
        image = _augment(image, seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)


def _augment(image: Image.Image, seed: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    angle = float(rng.uniform(-1.2, 1.2))
    tilted = image.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor="white")
    blurred = tilted.filter(ImageFilter.GaussianBlur(radius=0.7))
    dull = ImageEnhance.Contrast(blurred).enhance(0.9)
    array = np.asarray(dull).astype(np.float32)
    array += rng.normal(0, 7, size=array.shape)
    array = np.clip(array, 0, 255).astype(np.uint8)
    speckled = Image.fromarray(array)
    buffer = io.BytesIO()
    speckled.save(buffer, format="JPEG", quality=48)
    buffer.seek(0)
    return Image.open(buffer).convert("RGB")


def _write_pdf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(path), pagesize=letter)
    _width, height = letter
    pdf.setFont("Courier", 9)
    y = height - 48
    for line in text.splitlines():
        if y < 48:
            pdf.showPage()
            pdf.setFont("Courier", 9)
            y = height - 48
        pdf.drawString(40, y, line[:110])
        y -= 12
    pdf.save()


def _samples_readme() -> str:
    return textwrap.dedent(
        f"""\
        # Synthetic samples

        {SYNTHETIC_BANNER}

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
        """
    )
