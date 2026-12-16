import json
from pathlib import Path

import pandas as pd
from fhir.resources.R4B.bundle import Bundle

from medparse.extract.llm import LLMExtractor
from medparse.ingest import IngestedPage
from medparse.parse import parse_text
from medparse.spark import example_map_in_pandas, parse_paths_pandas

TEXT = """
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


def test_fhir_bundle_validates():
    doc = parse_text(TEXT, source_name="inline.txt")
    bundle = doc.to_fhir()
    Bundle.model_validate(bundle)
    types = [entry["resource"]["resourceType"] for entry in bundle["entry"]]
    assert bundle["resourceType"] == "Bundle"
    assert bundle["type"] == "collection"
    assert "Patient" in types
    assert "Observation" in types
    assert "DiagnosticReport" in types
    assert "DocumentReference" in types
    assert "Provenance" in types
    assert bundle["meta"]["security"][0]["code"] == "HTEST"
    observation = next(
        entry["resource"] for entry in bundle["entry"] if entry["resource"]["resourceType"] == "Observation"
    )
    assert observation["code"]["coding"][0]["code"] == "2345-7"
    assert observation["valueQuantity"]["code"] == "mg/dL"
    assert observation["interpretation"][0]["coding"][0]["code"] == "H"
    assert observation["extension"][0]["url"] == "urn:medparse:fhir:source-provenance"


class _FakeClient:
    def complete_json(self, prompt, schema):
        assert "Glucose" in prompt
        assert "properties" in schema or "type" in schema
        return {
            "document_type": "lab_report",
            "effective": "2026-02-11T07:40:00",
            "patient": {
                "family": "Shah",
                "given": ["Amara"],
                "birth_date": "1978-04-02",
                "gender": "female",
                "mrn": "SYN-10001",
                "confidence": 0.8,
            },
            "observations": [
                {
                    "name": "Glucose",
                    "value": 128,
                    "unit": "mg/dL",
                    "reference_low": 70,
                    "reference_high": 99,
                    "flag": "H",
                    "category": "laboratory",
                    "confidence": 0.77,
                    "snippet": "Glucose 128",
                }
            ],
            "note": "",
        }


def test_llm_extractor_normalizes_like_rules():
    extracted = LLMExtractor(_FakeClient()).extract([IngestedPage(page=1, text=TEXT)])
    assert extracted.extractor == "llm"
    assert extracted.patient.family == "Shah"
    assert extracted.observations[0].name == "Glucose"
    assert extracted.observations[0].confidence == 0.77


def test_openai_client_parses_fenced_json(monkeypatch):
    from medparse.extract.llm import OpenAICompatibleClient

    class _Response:
        status_code = 200
        text = ""

        def json(self):
            return {
                "choices": [
                    {"message": {"content": '```json\n{"document_type": "unknown", "patient": {}}\n```'}}
                ]
            }

    class _Client:
        def __init__(self, timeout):
            self.timeout = timeout

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers, json):
            assert url.endswith("/chat/completions")
            assert headers["Authorization"].startswith("Bearer ")
            assert json["response_format"]["type"] == "json_schema"
            return _Response()

    monkeypatch.setattr("httpx.Client", _Client)
    client = OpenAICompatibleClient(api_key="test-key", model="demo")
    payload = client.complete_json("hello", {"type": "object"})
    assert payload["document_type"] == "unknown"


def test_spark_helper_does_not_import_pyspark(tmp_path: Path):
    import sys

    import medparse.spark as spark

    assert "pyspark" not in sys.modules
    assert "mapInPandas" in example_map_in_pandas()
    target = tmp_path / "note.txt"
    target.write_text(TEXT, encoding="utf-8")
    # .txt is unsupported on purpose: the batch records the error and continues.
    frame = pd.DataFrame({"path": [str(target), str(tmp_path / "missing.pdf")]})
    out = parse_paths_pandas(frame)
    assert list(out["error"])
    assert spark.SPARK_DDL.startswith("path string")


def test_spark_parses_text_pdf(tmp_path: Path):
    from medparse.synthetic import _write_pdf

    pdf = tmp_path / "lab.pdf"
    _write_pdf(pdf, TEXT)
    out = parse_paths_pandas(pd.DataFrame({"path": [str(pdf)]}))
    assert out.loc[0, "error"] == ""
    payload = json.loads(out.loc[0, "flat_json"])
    assert payload["patient"]["mrn"] == "SYN-10001"
    assert out.loc[0, "n_observations"] >= 1


DATE_ONLY_DISCHARGE = """
DISCHARGE SUMMARY
SYNTHETIC DOCUMENT - NOT REAL PHI - NOT FOR CLINICAL USE
Patient: Amara Shah
DOB: 1978-04-02
MRN: SYN-10001
Sex: F
Discharged: 2026-02-14

Problems
- Type 2 diabetes mellitus
- Essential hypertension

Medications
- Metformin 500 mg PO BID

Results
Glucose         128      mg/dL            70-99       H
"""


def test_fhir_bundle_validates_for_date_only_document():
    # Regression: date-only documents used to fail validation because
    # Observation was written with the invalid "effectiveDate" element.
    doc = parse_text(DATE_ONLY_DISCHARGE, source_name="inline.txt")
    assert doc.effective == "2026-02-14"
    bundle = doc.to_fhir()
    Bundle.model_validate(bundle)
    resources = [entry["resource"] for entry in bundle["entry"]]
    observations = [r for r in resources if r["resourceType"] == "Observation"]
    assert observations
    for observation in observations:
        assert "effectiveDate" not in observation
        assert observation["effectiveDateTime"] == "2026-02-14"
    report = next(r for r in resources if r["resourceType"] == "DiagnosticReport")
    assert report["effectiveDateTime"].startswith("2026-02-14")
