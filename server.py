"""Web server: python server.py, then open http://localhost:8000"""

from __future__ import annotations

import os
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from docextract import gemini
from docextract.agent import EngineChoice, run
from docextract.loader import MAX_BYTES, LoadedDocument, LoadError, load_bytes, load_file
from docextract.schema import ExtractedDocument, ValidationReport
from docextract.validate import validate

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

SAMPLES = {
    "01_gst_tax_invoice.pdf": "GST tax invoice",
    "02_studio_invoice.pdf": "US studio invoice",
    "03_euro_invoice.txt": "Euro text invoice",
    "04_cafe_receipt.png": "Café receipt photo",
    "05_grocery_receipt.jpg": "Grocery receipt photo",
    "06_purchase_order.pdf": "Purchase order",
    "07_email_order.txt": "Order written as an email",
    "08_bad_invoice.pdf": "Invoice with errors",
    "09_scanned_invoice.pdf": "Scanned PDF invoice",
}

app = FastAPI(title="Document Data Extractor")


class RevalidateRequest(BaseModel):
    data: ExtractedDocument
    text: str = ""


def _process(document: LoadedDocument, engine: EngineChoice) -> dict:
    try:
        result = run(document, engine)
    except gemini.EngineError as error:
        raise HTTPException(502, str(error)) from error
    return result.model_dump() | {"text": document.text, "previews": document.previews()}


@app.get("/api/info")
def info() -> dict:
    return {"gemini_ready": bool(gemini.api_key()), "model": gemini.model_name(),
            "samples": [{"file": f, "label": label} for f, label in SAMPLES.items()]}


# Plain `def` endpoints: FastAPI runs them in a thread pool, so OCR does not block.
@app.post("/api/extract")
def extract(file: UploadFile = File(...), engine: EngineChoice = Form("auto")) -> dict:
    data = file.file.read(MAX_BYTES + 1)
    try:
        document = load_bytes(Path(file.filename or "upload").name, data)
    except LoadError as error:
        raise HTTPException(422, str(error)) from error
    return _process(document, engine)


@app.post("/api/samples/{name}")
def extract_sample(name: str, engine: EngineChoice = "auto") -> dict:
    if name not in SAMPLES:
        raise HTTPException(404, "No such sample")
    return _process(load_file(ROOT / "samples" / name), engine)


@app.post("/api/validate")
def revalidate(request: RevalidateRequest) -> ValidationReport:
    """Re-run the checks after a person edits a value in the UI."""
    return validate(request.data, request.text)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "web" / "index.html")


app.mount("/", StaticFiles(directory=ROOT / "web"), name="web")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("PORT", "8000")))
