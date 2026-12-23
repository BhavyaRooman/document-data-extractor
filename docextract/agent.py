"""The agent loop: read -> extract -> validate -> repair once -> report."""

from __future__ import annotations

import time
from typing import Literal, Optional

from pydantic import BaseModel

from . import gemini
from .loader import LoadedDocument
from .offline import extract_offline
from .schema import ExtractedDocument, ValidationReport
from .validate import validate

EngineChoice = Literal["auto", "gemini", "offline"]


class Step(BaseModel):
    name: str
    detail: str
    ok: bool = True
    seconds: float = 0.0


class Result(BaseModel):
    file: str
    engine: str
    data: ExtractedDocument
    validation: ValidationReport
    steps: list[Step]


def _score(report: ValidationReport) -> tuple[int, int]:
    return report.failures, report.warnings


def run(document: LoadedDocument, engine: EngineChoice = "auto") -> Result:
    steps: list[Step] = []
    clock = time.perf_counter()

    def step(name: str, detail: str, ok: bool = True) -> None:
        nonlocal clock
        now = time.perf_counter()
        steps.append(Step(name=name, detail=detail, ok=ok, seconds=round(now - clock, 2)))
        clock = now

    source = {"embedded": "PDF text layer", "ocr": "OCR", "plain": "plain text"}[document.text_source]
    step("Read", f"{len(document.text.split())} words from {source}")
    steps[0].seconds = round(document.seconds, 2)

    data: Optional[ExtractedDocument] = None
    used = "offline"
    if engine == "gemini" or (engine == "auto" and gemini.api_key()):
        try:
            data = gemini.extract_gemini(document)
            used = gemini.model_name()
            step("Extract", f"{len(data.line_items)} line items with {used}")
        except gemini.EngineError as error:
            if engine == "gemini":
                raise
            step("Extract", f"{error}. Falling back to offline rules", ok=False)
    if data is None:
        data = extract_offline(document.text)
        step("Extract", f"{len(data.line_items)} line items with offline rules")

    report = validate(data, document.text)
    step("Validate", f"{report.passed} passed, {report.warnings} warnings, {report.failures} failed",
         ok=not report.failures)

    if report.failures and used != "offline":
        problems = [c for c in report.checks if c.status == "fail"]
        try:
            retry = gemini.extract_gemini(document, data, problems)
            retry_report = validate(retry, document.text)
            # Keep the second answer only if the checks agree that it is better.
            if _score(retry_report) < _score(report):
                data, report = retry, retry_report
                step("Repair", f"Re-read the document: {report.failures} failures left", not report.failures)
            else:
                step("Repair", "Re-read the document: same result, so the error is likely in the document", False)
        except gemini.EngineError as error:
            step("Repair", f"Skipped. {error}", ok=False)

    return Result(file=document.name, engine=used, data=data, validation=report, steps=steps)
