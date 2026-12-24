# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path

import duckdb
import pandas as pd
from typer.testing import CliRunner

from medparse.analytics import records_to_frames, to_duckdb
from medparse.cli import app
from medparse.synthetic import _write_pdf
from medparse.types import ConditionRec, MedicationRec, ObservationRec, ParsedDocument, PatientInfo

LAB = """LABORATORY REPORT
SYNTHETIC DOCUMENT - NOT REAL PHI - NOT FOR CLINICAL USE
Patient: Example Person
DOB: 1978-04-02
MRN: SYN-ABC
Sex: F
Collected: 2026-02-11 07:40
Results
Glucose           128     mg/dL             70-99       H
"""
RUNNER = CliRunner()


def test_empty_frames_have_same_columns_and_sql_types_as_populated_frames():
    document = ParsedDocument(
        document_id="synthetic-1",
        source_path="example.pdf",
        patient=PatientInfo(mrn="SYN-1"),
        observations=[ObservationRec(name="Glucose", value=100)],
        medications=[MedicationRec(name="example", dose=1, frequency="daily")],
        conditions=[ConditionRec(text="example")],
    )
    full = records_to_frames([document])
    empty = records_to_frames([])
    for name in full:
        assert empty[name].empty
        assert not empty[name].columns.empty
        assert list(empty[name].columns) == list(full[name].columns)
        assert empty[name].dtypes.equals(full[name].dtypes)
    with to_duckdb(empty) as db, to_duckdb(full) as populated:
        for name in full:
            assert db.execute(f"SELECT count(*) FROM {name}").fetchone() == (0,)
            assert (
                db.execute(f"DESCRIBE {name}").fetchall() == populated.execute(f"DESCRIBE {name}").fetchall()
            )
        assert (
            dict((row[0], row[1]) for row in db.execute("DESCRIBE medications").fetchall())["dose"]
            == "DOUBLE"
        )


def test_analyze_lab_only_and_nested_output_rerun(tmp_path: Path):
    source = tmp_path / "docs"
    pdf = source / "sample.pdf"
    _write_pdf(pdf, LAB)
    output = source / "analysis"
    first = RUNNER.invoke(app, ["analyze", str(pdf), "--out", str(output)])
    assert first.exit_code == 0, first.exception
    assert pd.read_csv(output / "medications.csv").empty
    assert pd.read_csv(output / "conditions.csv").empty
    with duckdb.connect(str(output / "cohort.duckdb"), read_only=True) as db:
        assert db.execute("SELECT count(*) FROM observations").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM medications").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM conditions").fetchone() == (0,)

    # An unrelated parsed export nested under the same input must not be skipped.
    other = source / "extra" / "record.json"
    other.parent.mkdir()
    ParsedDocument(
        document_id="synthetic-2",
        source_path="other.pdf",
        patient=PatientInfo(mrn="SYN-2"),
        observations=[ObservationRec(name="Glucose", value=90, unit="mg/dL")],
    ).save(str(other))
    note = output / "keep.txt"
    note.write_text("not an analysis artifact", encoding="utf-8")
    for _ in range(2):
        result = RUNNER.invoke(app, ["analyze", str(source), "--out", str(output)])
        assert result.exit_code == 0, result.exception
        stats = json.loads((output / "cohort_stats.json").read_text())
        assert stats["n_observations"] == 2
        assert stats["n_documents"] == 2
        assert stats["n_patients"] == 2
        assert note.read_text(encoding="utf-8") == "not an analysis artifact"

    old_db = (output / "cohort.duckdb").read_bytes()
    (source / "malformed.json").write_text("{}", encoding="utf-8")
    failed = RUNNER.invoke(app, ["analyze", str(source), "--out", str(output)])
    assert failed.exit_code != 0
    assert (output / "cohort.duckdb").read_bytes() == old_db


def test_analyze_only_medications_then_empty_observations(tmp_path: Path):
    doc_path = tmp_path / "medications.json"
    output = tmp_path / "out"
    patient = PatientInfo(mrn="SYN-3")
    ParsedDocument(
        document_id="synthetic-3",
        source_path="example.pdf",
        effective="2026-01-01",
        patient=patient,
        medications=[MedicationRec(name="example", dose=2, frequency="daily")],
    ).save(str(doc_path))
    result = RUNNER.invoke(app, ["analyze", str(doc_path), "--out", str(output)])
    assert result.exit_code == 0, result.exception
    assert pd.read_csv(output / "observations.csv").empty
    assert (output / "charts" / "medication_timeline.png").exists()
    with duckdb.connect(str(output / "cohort.duckdb"), read_only=True) as db:
        assert db.execute("SELECT dose FROM medications").fetchone() == (2.0,)
        assert db.execute("SELECT count(*) FROM observations").fetchone() == (0,)
    ParsedDocument(document_id="synthetic-3", source_path="example.pdf", patient=patient).save(str(doc_path))
    result = RUNNER.invoke(app, ["analyze", str(doc_path), "--out", str(output)])
    assert result.exit_code == 0, result.exception
    assert not (output / "charts" / "medication_timeline.png").exists()
    assert pd.read_csv(output / "medications.csv").empty


def test_analyze_disallows_input_directory_as_output(tmp_path: Path):
    _write_pdf(tmp_path / "lab.pdf", LAB)
    result = RUNNER.invoke(app, ["analyze", str(tmp_path), "--out", str(tmp_path)])
    assert result.exit_code != 0
    assert not (tmp_path / "cohort.duckdb").exists()


def test_failed_writer_preserves_previous_outputs(tmp_path: Path, monkeypatch):
    from medparse import analytics

    doc = ParsedDocument(document_id="synthetic-4", source_path="example.pdf")
    frames = records_to_frames([doc])
    output = tmp_path / "out"
    analytics.write_outputs(frames, output)
    prior = {path.name: path.read_bytes() for path in output.iterdir() if path.is_file()}

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic writer failure")

    monkeypatch.setattr(analytics, "plot_abnormal_counts", fail)
    import pytest

    with pytest.raises(RuntimeError, match="synthetic writer failure"):
        analytics.write_outputs(frames, output)
    assert {path.name: path.read_bytes() for path in output.iterdir() if path.is_file()} == prior
    assert not list(output.glob(".medparse-*"))
