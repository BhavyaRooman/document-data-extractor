"""End-to-end tests with the offline engine and a stubbed model."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from docextract import agent, gemini
from docextract.loader import LoadError, load_bytes, load_file
from docextract.schema import ExtractedDocument
from server import app

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
client = TestClient(app)


def expected(stem):
    data = json.loads((SAMPLES / "expected" / f"{stem}.json").read_text("utf-8"))
    return ExtractedDocument.model_validate(data)


@pytest.mark.parametrize("name,status", [
    ("01_gst_tax_invoice.pdf", "valid"), ("02_studio_invoice.pdf", "valid"),
    ("03_euro_invoice.txt", "valid"), ("04_cafe_receipt.png", "valid"),
    ("06_purchase_order.pdf", "valid"), ("08_bad_invoice.pdf", "invalid"),
])
def test_offline_samples(name, status):
    result = agent.run(load_file(SAMPLES / name), "offline")
    want = expected(Path(name).stem)
    assert result.validation.status == status
    assert (result.data.total, result.data.issue_date, len(result.data.line_items)) == (
        want.total, want.issue_date, len(want.line_items))


def test_repair_keeps_the_better_answer(monkeypatch):
    good = expected("02_studio_invoice")
    bad = good.model_copy(update={"total": 1.0})
    monkeypatch.setattr(gemini, "extract_gemini", lambda doc, previous=None, problems=None: good if previous else bad)
    result = agent.run(load_file(SAMPLES / "02_studio_invoice.pdf"), "gemini")
    assert result.data.total == good.total
    assert result.steps[-1].name == "Repair" and result.steps[-1].ok


def test_document_errors_are_reported_not_hidden(monkeypatch):
    printed = expected("08_bad_invoice")
    monkeypatch.setattr(gemini, "extract_gemini", lambda *a, **k: printed)
    result = agent.run(load_file(SAMPLES / "08_bad_invoice.pdf"), "gemini")
    assert result.validation.status == "invalid" and result.data.total == 4482.0


def test_auto_falls_back_when_the_api_fails(monkeypatch):
    def broken(*a, **k):
        raise gemini.EngineError("quota reached")
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(gemini, "extract_gemini", broken)
    result = agent.run(load_file(SAMPLES / "03_euro_invoice.txt"), "auto")
    assert result.engine == "offline" and any("quota" in s.detail for s in result.steps)


@pytest.mark.parametrize("data", [b"", b"   \n", b"%PDF-1.4 broken", b"\x00\x01\x02\x03"])
def test_unreadable_files(data):
    with pytest.raises(LoadError):
        load_bytes("x", data)


def test_api():
    assert len(client.get("/api/info").json()["samples"]) == 9
    text = (SAMPLES / "03_euro_invoice.txt").read_bytes()
    body = client.post("/api/extract", files={"file": ("a.txt", text)}, data={"engine": "offline"}).json()
    assert body["validation"]["status"] == "valid"
    body["data"]["total"] = 1
    report = client.post("/api/validate", json={"data": body["data"], "text": body["text"]}).json()
    assert report["status"] == "invalid"
    assert client.post("/api/extract", files={"file": ("a.pdf", b"%PDF-bad")}).status_code == 422
    assert client.post("/api/samples/nope.pdf").status_code == 404
