"""Local UI routes, date order, lazy imports, and the ui command."""

from __future__ import annotations

import importlib
import re
import subprocess
import sys
import tempfile
import webbrowser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from medparse.cli import app
from medparse.errors import MedparseError
from medparse.synthetic import _write_pdf
from medparse.ui.catalog import LOCAL_BANNER, UI_INSTALL_HINT
from medparse.ui.launch import (
    UiExtraMissing,
    _schedule_browser,
    browser_url,
    is_loopback,
    load_runtime,
    serve,
)
from medparse.ui.server import _cleanup, create_app, safe_filename

LAB = """
Riverside Synthetic Medical Center
SYNTHETIC DOCUMENT - NOT REAL PHI - NOT FOR CLINICAL USE

LABORATORY REPORT

Patient: Doe, Jane Q
DOB: 04/02/1978
MRN: SYN-42
Sex: F
Collected: 2026-02-11 07:40

Results
Glucose           128     mg/dL             70-99       H

Medications
- Metformin 500 mg PO BID
"""

RUNNER = CliRunner()
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _plain(text: str) -> str:
    """Drop Rich color codes. They can split a flag such as ``--host``."""

    return _ANSI.sub("", text)


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app()) as test_client:
        yield test_client


def _post(client: TestClient, *, file=None, **fields):
    data = {key: value for key, value in fields.items() if value is not None}
    files = {"file": file} if file is not None else {"unused": ("", b"")}
    return client.post("/api/parse", data=data, files=files)


def _pdf_bytes(tmp_path: Path) -> bytes:
    target = tmp_path / "lab.pdf"
    _write_pdf(target, LAB)
    return target.read_bytes()


def test_page_is_local_and_self_contained(client: TestClient):
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    assert LOCAL_BANNER in html
    assert "Experimental" in html
    assert "Not a diagnostic tool" in html
    assert "MDY (month first)" in html
    assert "Mode changed" in html
    lowered = html.lower()
    for blocked in ("cdn", "googleapis", "jsdelivr", "unpkg", "cloudflare"):
        assert blocked not in lowered
    assert "<script src" not in lowered
    assert 'rel="stylesheet"' not in lowered
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert "access-control-allow-origin" not in response.headers
    assert client.get("/favicon.ico").status_code == 204


def test_meta_lists_engines_and_samples(client: TestClient):
    response = client.get("/api/meta")
    assert response.status_code == 200
    payload = response.json()
    assert payload["local_only"] is True
    assert payload["banner"] == LOCAL_BANNER
    assert payload["extractor"] == "rules"
    assert payload["date_orders"] == ["MDY", "DMY"]
    engines = {item["id"]: item for item in payload["engines"]}
    assert set(engines) == {"auto", "off", "force", "tesseract", "doctr", "paddleocr"}
    assert engines["auto"]["available"] is True
    assert engines["off"]["available"] is True
    assert engines["tesseract"]["available"] is True
    assert engines["force"]["available"] is True
    assert isinstance(engines["doctr"]["available"], bool)
    assert isinstance(engines["paddleocr"]["available"], bool)
    assert "detail" in engines["doctr"]
    samples = {item["id"]: item for item in payload["samples"]}
    assert set(samples) == {"lab_pdf", "discharge_png", "ecg_csv", "ecg_printout"}
    assert samples["ecg_printout"]["kind"] == "ecg"
    assert samples["lab_pdf"]["kind"] == "document"


def test_synthetic_lab_pdf_returns_tables_and_fhir(client: TestClient):
    response = _post(client, sample="lab_pdf", mode="document", date_order="MDY", ocr="off")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "document"
    assert body["patient"]["name"] == "Amara Shah"
    assert body["patient"]["birth_date"] == "1978-04-02"
    assert body["patient"]["mrn"] == "SYN-10001"
    assert body["extractor"] == "rules"
    names = {item["name"] for item in body["observations"]}
    assert "Glucose" in names
    assert body["fhir"]["resourceType"] == "Bundle"
    types = {entry["resource"]["resourceType"] for entry in body["fhir"]["entry"]}
    assert {"Patient", "Observation", "DocumentReference"} <= types
    assert "Amara Shah" in body["markdown"]
    assert "medparse-ui-" not in response.text
    assert body["filename"].endswith(".pdf")
    assert "/" not in body["filename"]


def test_scanned_discharge_includes_frequency_per_day(client: TestClient):
    response = _post(client, sample="discharge_png", mode="document", date_order="MDY", ocr="auto")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["document_type"] == "discharge_summary"
    problems = {item["text"] for item in body["conditions"]}
    assert "Type 2 diabetes mellitus" in problems
    meds = {item["name"]: item for item in body["medications"]}
    assert meds["Metformin"]["frequency"] == "BID"
    assert meds["Metformin"]["frequency_per_day"] == 2.0
    assert meds["Lisinopril"]["frequency_per_day"] == 1.0
    types = {entry["resource"]["resourceType"] for entry in body["fhir"]["entry"]}
    assert "MedicationStatement" in types
    assert "Condition" in types


def test_ecg_csv_and_printout_samples(client: TestClient):
    csv_response = _post(client, sample="ecg_csv", mode="ecg")
    assert csv_response.status_code == 200, csv_response.text
    csv_body = csv_response.json()
    assert csv_body["experimental"] is True
    assert csv_body["diagnostic"] is False
    assert csv_body["disclaimer"] == "Experimental. Not a diagnostic tool."
    assert csv_body["experimental_trace"] is False
    assert 55 < csv_body["features"]["heart_rate_bpm"] < 100
    assert csv_body["features"]["qrs_count"] >= 2
    assert len(csv_body["signal"]["signal_mv"]) > 50
    assert len(csv_body["signal"]["time_s"]) == len(csv_body["signal"]["signal_mv"])

    image = _post(client, sample="ecg_printout", mode="ecg")
    assert image.status_code == 200, image.text
    image_body = image.json()
    assert image_body["experimental_trace"] is True
    assert image_body["features"]["heart_rate_bpm"] > 30
    assert image_body["signal"]["peaks_s"]
    assert any(
        "Experimental" in note or "experimental" in note.lower() for note in image_body["features"]["notes"]
    )


def test_date_order_through_the_ui_api(client: TestClient, tmp_path: Path):
    payload = _pdf_bytes(tmp_path)
    month_first = _post(
        client,
        mode="document",
        date_order="MDY",
        ocr="off",
        file=("lab.pdf", payload, "application/pdf"),
    )
    day_first = _post(
        client,
        mode="document",
        date_order="DMY",
        ocr="off",
        file=("../../lab.pdf", payload, "application/pdf"),
    )
    assert month_first.status_code == 200, month_first.text
    assert day_first.status_code == 200, day_first.text
    assert month_first.json()["patient"]["birth_date"] == "1978-04-02"
    assert day_first.json()["patient"]["birth_date"] == "1978-02-04"
    assert month_first.json()["observations"][0]["value"] == 128
    meds = {item["name"]: item for item in month_first.json()["medications"]}
    assert meds["Metformin"]["frequency_per_day"] == 2.0
    assert day_first.json()["filename"] == "lab.pdf"
    assert "medparse-ui-" not in day_first.text
    rejected = _post(
        client,
        mode="document",
        date_order="YMD",
        ocr="off",
        file=("lab.pdf", payload, "application/pdf"),
    )
    assert rejected.status_code == 400
    assert "MDY" in rejected.json()["detail"]


def test_upload_is_removed(client: TestClient, tmp_path: Path, monkeypatch):
    payload = _pdf_bytes(tmp_path)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    before = set(tmp_path.iterdir())
    response = _post(
        client,
        mode="document",
        date_order="MDY",
        ocr="off",
        file=("lab.pdf", payload, "application/pdf"),
    )
    assert response.status_code == 200, response.text
    assert set(tmp_path.iterdir()) == before


def test_parse_rejects_bad_requests(client: TestClient, tmp_path: Path, monkeypatch):
    pdf = _pdf_bytes(tmp_path)
    missing = _post(client, mode="document")
    assert missing.status_code == 400
    both = _post(
        client,
        sample="lab_pdf",
        mode="document",
        file=("lab.pdf", pdf, "application/pdf"),
    )
    assert both.status_code == 400
    assert "not both" in both.json()["detail"]
    unknown = _post(client, sample="not-a-sample", mode="document")
    assert unknown.status_code == 400
    bad_mode = _post(client, sample="lab_pdf", mode="spellcheck")
    assert bad_mode.status_code == 400
    csv_as_document = _post(
        client,
        mode="document",
        file=("wave.csv", b"# fs=250\nsample,time_s,signal_mv\n0,0,0.1\n", "text/csv"),
    )
    assert csv_as_document.status_code == 400
    assert "ECG" in csv_as_document.json()["detail"]
    pdf_as_ecg = _post(client, mode="ecg", file=("lab.pdf", pdf, "application/pdf"))
    assert pdf_as_ecg.status_code == 400
    assert "PDF" in pdf_as_ecg.json()["detail"]
    empty = _post(client, mode="document", file=("empty.pdf", b"", "application/pdf"))
    assert empty.status_code == 400
    unknown_engine = _post(
        client,
        mode="document",
        ocr="no-such-engine",
        file=("lab.pdf", pdf, "application/pdf"),
    )
    assert unknown_engine.status_code == 400
    monkeypatch.setattr(
        "medparse.ui.server.engine_catalog",
        lambda: [
            {
                "id": "doctr",
                "label": "docTR",
                "available": False,
                "detail": "Not installed. pip install 'medparse[doctr]'.",
            }
        ],
    )
    unavailable = _post(
        client,
        mode="document",
        ocr="doctr",
        file=("lab.pdf", pdf, "application/pdf"),
    )
    assert unavailable.status_code == 400
    assert "medparse[doctr]" in unavailable.json()["detail"]
    monkeypatch.setattr("medparse.ui.server.MAX_UPLOAD_BYTES", 8)
    oversized = _post(client, mode="document", file=("lab.pdf", b"0123456789", "application/pdf"))
    assert oversized.status_code == 413


def test_parser_errors_are_returned_as_400(client: TestClient, tmp_path: Path, monkeypatch):
    pdf = _pdf_bytes(tmp_path)

    def broken_parse(*args, **kwargs):
        raise MedparseError("unreadable page")

    monkeypatch.setattr("medparse.ui.server.parse", broken_parse)
    parsed = _post(client, mode="document", ocr="off", file=("lab.pdf", pdf, "application/pdf"))
    assert parsed.status_code == 400
    assert parsed.json()["detail"] == "unreadable page"

    def bad_wave(path):
        raise ValueError("bad csv")

    monkeypatch.setattr("medparse.ui.server.load_waveform", bad_wave)
    waveform = _post(client, mode="ecg", file=("wave.csv", b"# fs=250\nsignal_mv\n1\n", "text/csv"))
    assert waveform.status_code == 400
    assert waveform.json()["detail"] == "bad csv"


def test_empty_waveform_is_rejected(client: TestClient, monkeypatch):
    monkeypatch.setattr(
        "medparse.ui.server.load_waveform", lambda path: (__import__("numpy").array([]), 250.0)
    )
    response = _post(
        client,
        mode="ecg",
        file=("wave.csv", b"# fs=250\nsample,signal_mv\n", "text/csv"),
    )
    assert response.status_code == 400
    assert "waveform" in response.json()["detail"].lower()


def test_safe_filename_strips_directories(tmp_path: Path):
    assert safe_filename("../../etc/passwd.pdf", fallback="upload") == "passwd.pdf"
    assert safe_filename("Report.PDF", fallback="upload") == "Report.pdf"
    assert safe_filename("", fallback="upload") == "upload"
    assert safe_filename("a.toolongextension", fallback="upload") == "a"
    loose = tmp_path / "loose.txt"
    loose.write_text("x", encoding="utf-8")
    _cleanup(None)
    _cleanup(loose)
    assert not loose.exists()


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("127.0.0.1", True),
        ("localhost", True),
        ("::1", True),
        ("[::1]", True),
        ("127.8.8.8", True),
        ("0.0.0.0", False),
        ("::", False),
        ("192.168.0.12", False),
        ("example.com", False),
    ],
)
def test_loopback_detection(host: str, expected: bool):
    assert is_loopback(host) is expected


def test_browser_url_uses_loopback_for_wildcards():
    assert browser_url("127.0.0.1", 8000) == "http://127.0.0.1:8000/"
    assert browser_url("0.0.0.0", 8000) == "http://127.0.0.1:8000/"
    assert browser_url("::1", 8000) == "http://[::1]:8000/"


def test_schedule_browser_opens_the_local_url(monkeypatch):
    opened: list[str] = []
    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url) or True)

    class Immediate:
        def __init__(self, interval, function, args=None, kwargs=None):
            self.function = function
            self.args = list(args or [])

        def start(self) -> None:
            self.function(*self.args)

    import medparse.ui.launch as launch

    monkeypatch.setattr(launch.threading, "Timer", Immediate)
    _schedule_browser("http://127.0.0.1:8000/")
    assert opened == ["http://127.0.0.1:8000/"]


def test_ui_help_lists_local_flags(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    result = RUNNER.invoke(app, ["ui", "--help"], color=True)
    text = _plain(result.stdout)
    assert result.exit_code == 0
    assert "--host" in text
    assert "--port" in text
    assert "--no-browser" in text
    assert "127.0.0.1" in text
    assert "8000" in text
    listed = RUNNER.invoke(app, ["--help"], color=True)
    assert listed.exit_code == 0
    assert "ui" in _plain(listed.stdout)


def test_ui_command_binds_loopback_and_warns_otherwise(monkeypatch):
    import uvicorn

    calls: list[dict] = []

    def fake_run(application, **kwargs):
        calls.append(kwargs)

    monkeypatch.setattr(uvicorn, "run", fake_run)
    opened: list[str] = []
    monkeypatch.setattr("medparse.ui.launch._schedule_browser", lambda url: opened.append(url))

    quiet = RUNNER.invoke(app, ["ui", "--no-browser"])
    assert quiet.exit_code == 0, quiet.stdout
    assert calls[-1]["host"] == "127.0.0.1"
    assert calls[-1]["port"] == 8000
    assert "not a loopback" not in quiet.output.lower()
    assert opened == []

    custom = RUNNER.invoke(app, ["ui", "--host", "127.0.0.1", "--port", "8123"])
    assert custom.exit_code == 0, custom.stdout
    assert calls[-1]["host"] == "127.0.0.1"
    assert calls[-1]["port"] == 8123
    assert opened == ["http://127.0.0.1:8123/"]

    exposed = RUNNER.invoke(app, ["ui", "--host", "192.168.1.20", "--port", "9000", "--no-browser"])
    assert exposed.exit_code == 0, exposed.stdout
    assert calls[-1]["host"] == "192.168.1.20"
    assert "not a loopback" in exposed.output.lower()
    assert LOCAL_BANNER in exposed.output


def test_ui_command_hints_when_the_extra_is_missing(monkeypatch):
    import medparse.ui.launch as launch

    def boom(*args, **kwargs):
        raise launch.UiExtraMissing(UI_INSTALL_HINT)

    monkeypatch.setattr(launch, "serve", boom)
    result = RUNNER.invoke(app, ["ui", "--no-browser"])
    assert result.exit_code == 1
    assert "medparse[ui]" in result.output


def test_load_runtime_reports_a_missing_extra(monkeypatch):
    real = importlib.import_module

    def missing(name, package=None):
        if name in {"fastapi", "uvicorn"}:
            raise ImportError(name)
        return real(name, package)

    monkeypatch.setattr(importlib, "import_module", missing)
    with pytest.raises(UiExtraMissing, match=r"medparse\[ui\]"):
        load_runtime()


def test_load_runtime_reports_missing_multipart(monkeypatch):
    real = importlib.import_module

    def missing_multipart(name, package=None):
        if name == "medparse.ui.server":
            raise RuntimeError("Form data requires python-multipart to be installed.")
        return real(name, package)

    monkeypatch.setattr(importlib, "import_module", missing_multipart)
    with pytest.raises(UiExtraMissing, match=r"medparse\[ui\]"):
        load_runtime()


def test_load_runtime_reraises_unrelated_errors(monkeypatch):
    def boom(name, package=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(importlib, "import_module", boom)
    with pytest.raises(RuntimeError, match="boom"):
        load_runtime()


def test_core_import_does_not_load_the_ui_stack():
    script = "\n".join(
        [
            "import medparse, medparse.cli, medparse.ui, sys",
            "assert 'fastapi' not in sys.modules",
            "assert 'uvicorn' not in sys.modules",
            "assert 'medparse.ui.server' not in sys.modules",
            "assert 'medparse.ui.launch' not in sys.modules",
        ]
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr + completed.stdout


def test_serve_opens_the_browser_when_asked(monkeypatch):
    import uvicorn

    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: None)
    opened: list[str] = []
    monkeypatch.setattr("medparse.ui.launch._schedule_browser", lambda url: opened.append(url))
    serve(host="0.0.0.0", port=8000, open_browser=True)
    assert opened == ["http://127.0.0.1:8000/"]
