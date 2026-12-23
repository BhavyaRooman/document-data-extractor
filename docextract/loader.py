"""Reading PDF, image and text files into one common shape."""

from __future__ import annotations

import base64
import io
import threading
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
import pdfplumber
import pypdfium2
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 15 * 1024 * 1024
MAX_PAGES = 10
Image.MAX_IMAGE_PIXELS = 60_000_000

# PDFium is not thread-safe and the web server handles requests in threads.
_pdf_lock = threading.Lock()
_ocr_lock = threading.Lock()


class LoadError(ValueError):
    """The file cannot be read; the message is safe to show to the user."""


@dataclass
class LoadedDocument:
    name: str
    kind: str  # "pdf", "image" or "text"
    text: str
    text_source: str  # "embedded", "ocr" or "plain"
    data: bytes = b""
    mime: str = "text/plain"
    pages: list[Image.Image] = field(default_factory=list)
    seconds: float = 0.0  # time spent reading, including OCR

    def previews(self) -> list[str]:
        """Pages as JPEG data URLs for the UI."""
        urls = []
        for page in self.pages:
            image = page.copy()
            image.thumbnail((1400, 2000))
            buffer = io.BytesIO()
            image.save(buffer, "JPEG", quality=85)
            urls.append("data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode())
        return urls


@lru_cache(maxsize=1)
def _ocr_engine():
    from rapidocr_onnxruntime import RapidOCR  # slow import, only when needed

    return RapidOCR()


def ocr(image: Image.Image) -> str:
    """OCR an image and rebuild its rows, keeping wide gaps as column breaks."""
    with _ocr_lock:
        result, _ = _ocr_engine()(np.array(image.convert("RGB"))[:, :, ::-1])
    if not result:
        return ""
    words = []
    for box, text, _score in result:
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        words.append((min(xs), max(xs), sum(ys) / 4, max(ys) - min(ys), text))
    height = float(np.median([w[3] for w in words]))
    char_width = max(float(np.median([(w[1] - w[0]) / max(len(w[4]), 1) for w in words])), 1.0)
    rows: list[list] = []
    for word in sorted(words, key=lambda w: w[2]):
        if rows and abs(word[2] - np.mean([w[2] for w in rows[-1]])) < height * 0.5:
            rows[-1].append(word)
        else:
            rows.append([word])
    left = min(w[0] for w in words)
    lines = []
    for row in rows:
        line = ""
        for x0, _x1, _y, _h, text in sorted(row):
            column = int((x0 - left) / char_width)
            line += " " * max(column - len(line), 2 if line else 0) + text
        lines.append(line)
    return "\n".join(lines)


def _load_pdf(name: str, data: bytes) -> LoadedDocument:
    try:
        with _pdf_lock:
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                if len(pdf.pages) > MAX_PAGES:
                    raise LoadError(f"PDF has {len(pdf.pages)} pages; the limit is {MAX_PAGES}")
                text = "\n".join(p.extract_text(layout=True) or "" for p in pdf.pages)
            document = pypdfium2.PdfDocument(data)
            pages = [document[i].render(scale=2).to_pil().convert("RGB") for i in range(len(document))]
            document.close()
    except LoadError:
        raise
    except Exception as error:
        raise LoadError("This PDF could not be opened. It may be damaged or password-protected") from error
    source = "embedded"
    # A scanned PDF has pages but no text layer.
    if len("".join(text.split())) < 40:
        text, source = "\n".join(ocr(p) for p in pages), "ocr"
    return LoadedDocument(name, "pdf", text, source, data, "application/pdf", pages)


def _load_image(name: str, data: bytes) -> LoadedDocument:
    try:
        image = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise LoadError("Unsupported file. Use a PDF, PNG, JPG, WEBP or text file") from error
    image.thumbnail((3000, 3000))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return LoadedDocument(name, "image", ocr(image), "ocr", buffer.getvalue(), "image/png", [image])


def load_bytes(name: str, data: bytes) -> LoadedDocument:
    start = time.perf_counter()
    document = _load(name, data)
    document.seconds = time.perf_counter() - start
    return document


def _load(name: str, data: bytes) -> LoadedDocument:
    """Detect the type from the content, not from the file extension."""
    if not data:
        raise LoadError("The file is empty")
    if len(data) > MAX_BYTES:
        raise LoadError(f"The file is larger than {MAX_BYTES // 1024 // 1024} MB")
    if data[:1024].lstrip().startswith(b"%PDF"):
        return _load_pdf(name, data)
    if b"\x00" not in data[:4096]:
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                text = data.decode(encoding)
            except UnicodeDecodeError:
                continue
            if not text.strip():
                raise LoadError("The file has no text in it")
            return LoadedDocument(name, "text", text.expandtabs(4), "plain", data)
    return _load_image(name, data)


def load_file(path: str | Path) -> LoadedDocument:
    path = Path(path)
    return load_bytes(path.name, path.read_bytes())
