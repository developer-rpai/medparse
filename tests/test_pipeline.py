import json
from pathlib import Path

import numpy as np
from PIL import Image
from typer.testing import CliRunner

from medparse.analytics import cohort_stats, load_documents, records_to_frames, write_outputs
from medparse.benchmark import run_benchmark, score_document
from medparse.cli import app
from medparse.ecg import compute_features, digitize_image, load_waveform
from medparse.ecg.render import render_printout, synthesize_ecg
from medparse.ecg.waveform import save_csv
from medparse.errors import UnsupportedSourceError
from medparse.ml import train_baseline
from medparse.ocr import register_engine
from medparse.ocr.base import OCRResult
from medparse.parse import parse
from medparse.synthetic import render_corpus

RUNNER = CliRunner()

LAB = """
LABORATORY REPORT
SYNTHETIC DOCUMENT - NOT REAL PHI - NOT FOR CLINICAL USE
Patient: Amara Shah
DOB: 1978-04-02
MRN: SYN-10001
Sex: F
Collected: 2026-02-11 07:40
Results
Glucose           128     mg/dL             70-99       H
"""


def test_tesseract_reads_a_clean_scan(tmp_path: Path):
    from medparse.synthetic import _write_png

    png = tmp_path / "lab.png"
    _write_png(png, LAB, noisy=False, seed=1)
    doc = parse(png)
    assert doc.meta["ocr_engine"] == "tesseract"
    assert doc.patient.family == "Shah"
    assert doc.patient.mrn == "SYN-10001"
    glucose = next(item for item in doc.observations if item.name == "Glucose")
    assert glucose.value == 128
    assert glucose.flag == "H"
    assert glucose.provenance.bbox is not None
    assert glucose.provenance.page == 1


def test_plugin_ocr_engine(tmp_path: Path):
    class FakeEngine:
        name = "fake"

        def recognize(self, image):
            return OCRResult(text=LAB, words=[], width=image.width, height=image.height)

    register_engine("fake", FakeEngine)
    image = tmp_path / "page.png"
    Image.new("RGB", (32, 32), "white").save(image)
    doc = parse(image, ocr="fake")
    assert doc.meta["ocr_engine"] == "fake"
    assert doc.patient.mrn == "SYN-10001"
    assert doc.observations[0].loinc == "2345-7"


def test_unsupported_and_waveform_hint(tmp_path: Path):
    csv_path = tmp_path / "lead.csv"
    csv_path.write_text("signal_mv\n0\n", encoding="utf-8")
    try:
        parse(csv_path)
    except UnsupportedSourceError as exc:
        assert "medparse ecg" in str(exc)
    else:
        raise AssertionError("csv should not go through parse()")


def test_digital_roundtrip_and_benchmark(tmp_path: Path):
    render_corpus(tmp_path, noisy=False, seed=3)
    digital = tmp_path / "digital"
    report = run_benchmark(digital)
    assert report["suites"]["digital"]["precision"] >= 0.95
    assert report["suites"]["digital"]["recall"] >= 0.95
    sample = next(digital.glob("*_lab_*.pdf"))
    doc = parse(sample)
    assert doc.pages[0].text
    assert doc.sha256
    bundle_path = tmp_path / "out.fhir.json"
    doc.save(bundle_path, "fhir")
    assert json.loads(bundle_path.read_text())["resourceType"] == "Bundle"


def test_analytics_on_digital(tmp_path: Path):
    render_corpus(tmp_path / "docs", noisy=False, seed=3)
    documents = load_documents(tmp_path / "docs" / "digital")
    frames = records_to_frames(documents)
    stats = cohort_stats(frames)
    assert stats["n_patients"] >= 6
    assert stats["n_abnormal"] > 0
    glucose = frames["observations"]
    glucose = glucose[glucose["analyte"] == "Glucose"]
    assert not glucose.empty
    written = write_outputs(frames, tmp_path / "out")
    assert Path(written["observations_parquet"]).is_file()
    assert Path(written["lab_trends"]).is_file()
    import duckdb

    connection_check = duckdb.sql(f"SELECT * FROM '{Path(written['observations_parquet']).as_posix()}'").df()
    assert "analyte" in connection_check.columns


def test_ecg_features_and_digitizer(tmp_path: Path):
    signal = synthesize_ecg(fs=250, duration_s=10, hr_bpm=72, jitter_s=0.005, seed=4)
    features = compute_features(signal, 250, method="builtin")
    assert features.heart_rate_bpm is not None
    assert abs(features.heart_rate_bpm - 72) < 4
    assert features.sdnn_ms is not None
    assert features.qrs_count >= 8

    image = tmp_path / "strip.png"
    render_printout(
        image,
        signal,
        fs=250,
        header_lines=["ELECTROCARDIOGRAM", "Heart Rate: 72 bpm"],
        px_per_mm=10,
    )
    digitized = digitize_image(image)
    assert digitized.experimental is True
    recovered = digitized.as_array()
    assert abs(digitized.sampling_rate - 250) < 40
    score = _best_corr(signal, recovered)
    assert score > 0.8
    recovered_features = compute_features(
        recovered, digitized.sampling_rate, method="builtin", experimental_trace=True
    )
    assert recovered_features.heart_rate_bpm is not None
    assert abs(recovered_features.heart_rate_bpm - 72) < 8

    csv_path = tmp_path / "strip.csv"
    save_csv(csv_path, signal, 250)
    loaded, fs = load_waveform(csv_path)
    assert fs == 250
    assert np.allclose(loaded, signal, atol=1e-5)


def test_digitizer_does_not_invent_an_edge_qrs(tmp_path: Path):
    """The right-hand margin of a color printout used to become an extra R peak.

    Jonah Ellis's synthetic strip (seed 11, 72 bpm) has 12 QRS complexes in the
    CSV. The printout used to report 13, with a final RR near 468 ms, because
    the padded columns past the ink were read as a ~2 mV spike.
    """

    signal = synthesize_ecg(fs=250, duration_s=10, hr_bpm=72, jitter_s=0.008, seed=11)
    source = compute_features(signal, 250, method="builtin")
    image = tmp_path / "strip.png"
    render_printout(
        image,
        signal,
        fs=250,
        header_lines=["ELECTROCARDIOGRAM", "Heart Rate: 72 bpm"],
        px_per_mm=10,
    )
    digitized = digitize_image(image)
    assert digitized.experimental is True
    recovered = compute_features(
        digitized.as_array(),
        digitized.sampling_rate,
        method="builtin",
        experimental_trace=True,
    )
    assert recovered.qrs_count == source.qrs_count == 12
    assert recovered.rr_intervals_ms
    assert min(recovered.rr_intervals_ms) > 700
    assert recovered.heart_rate_bpm is not None
    assert source.heart_rate_bpm is not None
    assert abs(recovered.heart_rate_bpm - source.heart_rate_bpm) < 2
    assert float(np.max(np.abs(digitized.as_array()[-4:]))) < 0.6


def test_grayscale_printout_estimates_grid_spacing(tmp_path: Path):
    signal = synthesize_ecg(fs=250, duration_s=4, hr_bpm=72, jitter_s=0.0, seed=2)
    image = tmp_path / "color.png"
    render_printout(
        image,
        signal,
        fs=250,
        header_lines=["ELECTROCARDIOGRAM", "Heart Rate: 72 bpm"],
        px_per_mm=8,
    )
    gray = Image.open(image).convert("L").convert("RGB")
    digitized = digitize_image(gray)
    assert digitized.experimental is True
    assert digitized.px_per_mm is not None
    assert abs(digitized.px_per_mm - 8) <= 1
    assert all("Fell back to 10" not in note for note in digitized.notes)
    assert any("grayscale" in note.lower() for note in digitized.notes)


def test_score_counts_a_wrong_value_as_fp_and_fn():
    gold = {
        "document_type": "lab_report",
        "effective": "2026-01-01",
        "patient": {
            "family": "Shah",
            "given": ["Amara"],
            "birth_date": "1978-04-02",
            "gender": "female",
            "mrn": "SYN-1",
        },
        "observations": [
            {"name": "Glucose", "value": 128, "unit": "mg/dL", "flag": "H", "category": "laboratory"}
        ],
        "medications": [],
        "conditions": [],
    }
    pred = json.loads(json.dumps(gold))
    pred["observations"][0]["value"] = 200
    counts = score_document(pred, gold)
    assert counts["fp"] >= 1
    assert counts["fn"] >= 1


def test_cli_parse_analyze_ecg(tmp_path: Path):
    render_corpus(tmp_path / "samples", noisy=False, seed=1)
    pdf = next((tmp_path / "samples" / "digital").glob("*_lab_*.pdf"))
    parsed = tmp_path / "one.md"
    result = RUNNER.invoke(app, ["parse", str(pdf), "--format", "md", "--out", str(parsed)])
    assert result.exit_code == 0, result.stdout
    assert "MRN" in parsed.read_text(encoding="utf-8")

    analyzed = tmp_path / "analysis"
    result = RUNNER.invoke(app, ["analyze", str(tmp_path / "samples" / "digital"), "--out", str(analyzed)])
    assert result.exit_code == 0, result.stdout
    assert (analyzed / "cohort_stats.json").is_file()

    csv_path = next((tmp_path / "samples" / "ecg").glob("*.csv"))
    ecg_out = tmp_path / "ecg-out"
    result = RUNNER.invoke(app, ["ecg", str(csv_path), "--out", str(ecg_out), "--method", "builtin"])
    assert result.exit_code == 0, result.stdout
    payload = json.loads((ecg_out / "features.json").read_text(encoding="utf-8"))
    assert payload["heart_rate_bpm"] > 30
    assert (ecg_out / "trace.png").is_file()


def test_baseline_model_beats_chance():
    metrics = train_baseline(n=240, seed=0)
    assert 0.2 < metrics["positive_rate"] < 0.8
    assert metrics["roc_auc"] > 0.75


def _best_corr(original: np.ndarray, recovered: np.ndarray) -> float:
    def norm(values: np.ndarray) -> np.ndarray:
        centered = values - np.mean(values)
        scale = np.std(centered) or 1.0
        return centered / scale

    a = norm(original.astype(float))
    b = norm(recovered.astype(float))
    n = min(len(a), len(b))
    a = a[:n]
    b = b[:n]
    best = -1.0
    for lag in range(-8, 9):
        if lag < 0:
            score = float(np.mean(a[-lag:] * b[: n + lag]))
        elif lag > 0:
            score = float(np.mean(a[: n - lag] * b[lag:]))
        else:
            score = float(np.mean(a * b))
        best = max(best, score)
    return best
