"""Optional OCR adapters. These tests never download model weights."""

import importlib
import importlib.util
import sys
import types

import pytest
from PIL import Image

from medparse.errors import OCRUnavailableError
from medparse.ocr import get_engine
from medparse.ocr.doctr import DoctrEngine
from medparse.ocr.paddle import PaddleOCREngine, words_from_paddle
from medparse.parse import parse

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


def _doctr_export(text: str) -> dict:
    words = []
    y = 0.02
    for line in text.strip().splitlines():
        if not line.strip():
            y += 0.04
            continue
        words.append(
            {
                "value": line.strip(),
                "confidence": 0.97,
                "geometry": [[0.05, y], [0.80, y + 0.02]],
            }
        )
        y += 0.04
    return {"pages": [{"blocks": [{"lines": [{"words": words}]}]}]}


class _DoctrPredictor:
    def __call__(self, pages):
        assert pages and pages[0].shape[2] == 3

        class _Result:
            def export(self):
                return _doctr_export(LAB)

        return _Result()


class _PaddleV3:
    def predict(self, image):
        assert image.shape[2] == 3
        return [
            {
                "rec_texts": ["Glucose 128 mg/dL 70-99 H"],
                "rec_scores": [0.91],
                "rec_boxes": [[10, 20, 400, 40]],
            }
        ]


class _PaddleV2:
    def ocr(self, image):
        return [
            [
                [[[12, 30], [180, 30], [180, 48], [12, 48]], ("Hemoglobin 11.2 g/dL 12.0-15.5 L", 0.88)],
            ]
        ]


def test_optional_ocr_imports_do_not_load_the_packages():
    before = set(sys.modules)
    importlib.reload(sys.modules["medparse.ocr.doctr"])
    importlib.reload(sys.modules["medparse.ocr.paddle"])
    added = set(sys.modules) - before
    assert not any(name == "doctr" or name.startswith("doctr.") for name in added)
    assert not any(name == "paddleocr" or name.startswith("paddleocr.") for name in added)


def test_doctr_fake_page_parses_like_the_plugin_engine(tmp_path):
    image = tmp_path / "page.png"
    Image.new("RGB", (800, 1000), "white").save(image)
    doc = parse(image, ocr_engine=DoctrEngine(predictor=_DoctrPredictor()))
    assert doc.meta["ocr_engine"] == "doctr"
    assert doc.patient.mrn == "SYN-10001"
    assert doc.observations[0].loinc == "2345-7"
    assert doc.observations[0].value == 128


def test_doctr_loader_requests_pretrained_weights_without_vendoring_them(monkeypatch):
    calls = {}

    class _Result:
        def export(self):
            return {"pages": []}

    def ocr_predictor(pretrained=False):
        calls["pretrained"] = pretrained
        return lambda pages: _Result()

    models = types.SimpleNamespace(ocr_predictor=ocr_predictor)
    monkeypatch.setitem(sys.modules, "doctr", types.SimpleNamespace(models=models))
    monkeypatch.setitem(sys.modules, "doctr.models", models)
    result = DoctrEngine().recognize(Image.new("RGB", (8, 8), "white"))
    assert calls["pretrained"] is True
    assert result.text == ""


def test_missing_doctr_is_an_install_hint(monkeypatch):
    real_import = __import__

    def guarded(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "doctr" or name.startswith("doctr."):
            raise ImportError("blocked")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr("builtins.__import__", guarded)
    with pytest.raises(OCRUnavailableError, match="medparse\\[doctr\\]"):
        DoctrEngine().recognize(Image.new("RGB", (8, 8), "white"))


def test_paddle_v3_and_v2_results_become_word_boxes():
    v3 = words_from_paddle(
        [{"rec_texts": ["Sodium"], "rec_scores": [0.5], "rec_polys": [[[1, 2], [9, 2], [9, 8], [1, 8]]]}],
        100,
        40,
    )
    assert v3[0].text == "Sodium"
    assert v3[0].confidence == 0.5
    assert v3[0].x == 1
    box = [(0, 0), (10, 0), (10, 4), (0, 4)]
    v2 = words_from_paddle([[[box, ("BUN", 0.4)]]], 20, 10)
    assert v2[0].text == "BUN"
    assert words_from_paddle([None], 10, 10) == []


def test_paddle_engines_map_fake_results(tmp_path):
    image = tmp_path / "page.png"
    Image.new("RGB", (80, 40), "white").save(image)
    v3 = parse(image, ocr_engine=PaddleOCREngine(engine=_PaddleV3()))
    assert v3.meta["ocr_engine"] == "paddleocr"
    assert "Glucose" in v3.pages[0].text
    v2 = PaddleOCREngine(engine=_PaddleV2()).recognize(Image.new("RGB", (80, 40), "white"))
    assert "Hemoglobin" in v2.text
    assert v2.words[0].confidence == 0.88


def test_paddle_loader_falls_back_for_v2_constructor(monkeypatch):
    constructed = []

    class FakePaddle:
        def __init__(self, *args, **kwargs):
            if "use_doc_orientation_classify" in kwargs:
                raise TypeError("v2")
            constructed.append(kwargs)

        def ocr(self, image):
            return []

    module = types.SimpleNamespace(PaddleOCR=FakePaddle)
    monkeypatch.setitem(sys.modules, "paddleocr", module)
    result = PaddleOCREngine().recognize(Image.new("RGB", (8, 8), "white"))
    assert result.text == ""
    assert constructed[0]["lang"] == "en"


def test_missing_paddle_is_an_install_hint(monkeypatch):
    real_import = __import__

    def guarded(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "paddleocr" or name.startswith("paddleocr."):
            raise ImportError("blocked")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr("builtins.__import__", guarded)
    with pytest.raises(OCRUnavailableError, match="medparse\\[paddle\\]"):
        PaddleOCREngine().recognize(Image.new("RGB", (8, 8), "white"))


def test_registered_names():
    assert get_engine("doctr").name == "doctr"
    assert get_engine("paddleocr").name == "paddleocr"


@pytest.mark.skipif(importlib.util.find_spec("paddleocr") is None, reason="paddleocr is not installed")
def test_paddleocr_package_imports_without_running_a_model():
    import paddleocr

    assert paddleocr.__name__ == "paddleocr"
    assert get_engine("paddleocr").name == "paddleocr"
