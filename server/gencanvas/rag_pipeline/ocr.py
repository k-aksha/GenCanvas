"""Text in pictures: photos, and PDF pages that are only a picture of a page. Runs on this computer.

The Gemma model in Ollama reads them. If it cannot see pictures or does not answer, a Mac uses Apple's
own reader and other computers use RapidOCR. GENCANVAS_READER (gemma, apple or rapid) picks one. A misread
is possible, above all with handwriting.
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import threading
import urllib.request
from io import BytesIO
from pathlib import Path

IMAGE_EXT = {".jpg", ".jpeg", ".png"}
SIDE = 2400  # longer pictures are shrunk to this many pixels, which keeps memory in hand
FEW = 3
UNSURE = 0.5  # text the reader is less sure of than this is left out

_reader = None
_one = threading.Lock()


def lines(found: list[tuple[float, float, float, float, str]]) -> str:
    """Boxes of (left, top, right, bottom, text) as lines, read top to bottom and left to right.

    Boxes whose middles are within half a line of each other share a line. A wide gap becomes two spaces.
    """
    rows: list[list[tuple[float, float, float, float, str]]] = []
    for box in sorted(found, key=lambda b: (b[1] + b[3]) / 2):
        middle, height = (box[1] + box[3]) / 2, box[3] - box[1]
        if rows and abs(middle - sum((b[1] + b[3]) / 2 for b in rows[-1]) / len(rows[-1])) <= height / 2:
            rows[-1].append(box)
        else:
            rows.append([box])
    out = []
    for row in rows:
        row.sort()
        text = row[0][4]
        for before, box in zip(row, row[1:]):
            text += ("  " if box[0] - before[2] > (box[3] - box[1]) else " ") + box[4]
        out.append(text)
    return "\n".join(out)


def reader() -> str:
    return os.environ.get("GENCANVAS_READER") or "gemma"


def read_picture(picture) -> str:
    """The text in a PIL picture. Empty if there is none."""
    picture = picture.convert("RGB")
    picture.thumbnail((SIDE, SIDE))
    with _one:  # one picture at a time: each takes all the processor it can get
        name = reader()
        if name == "apple":
            return _apple(picture)
        if name == "rapid":
            return _rapid(picture)
        if name == "gemma":
            text = _gemma(picture)
            if text is not None:
                # On a picture with no writing the model can make some up, a year or a few letters. So a very short
                # reading stands only if the computer's own reader also sees writing there.
                return "" if len(text.split()) <= FEW and not _own(picture) else text
        return _own(picture)


def _own(picture) -> str:
    return _apple(picture) if sys.platform == "darwin" else _rapid(picture)


def _png(picture) -> bytes:
    out = BytesIO()
    picture.save(out, "PNG")
    return out.getvalue()


def _apple(picture) -> str:
    """Apple's Vision reader, which is part of macOS."""
    import objc
    import Vision
    from Foundation import NSData

    with objc.autorelease_pool():
        data = _png(picture)
        request = Vision.VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        request.setUsesLanguageCorrection_(True)
        request.setRecognitionLanguages_(["en-US"])
        handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(NSData.dataWithBytes_length_(data, len(data)), None)
        done, error = handler.performRequests_error_([request], None)
        if not done:
            raise RuntimeError(f"The Mac could not read the picture: {error}")
        width, height = picture.size
        found = []
        for seen in request.results() or []:
            box = seen.boundingBox()  # fractions of the picture, measured from its bottom left
            found.append((box.origin.x * width, (1 - box.origin.y - box.size.height) * height,
                          (box.origin.x + box.size.width) * width, (1 - box.origin.y) * height,
                          str(seen.topCandidates_(1)[0].string())))
    return lines(found)


def _ollama(path: str, body: dict) -> dict:
    url = os.environ.get("GENCANVAS_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    request = urllib.request.Request(url + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as reply:
        return json.load(reply)


ASK = ("Copy out all the text in this picture, line by line, exactly as written. "
       "Do not correct, explain or add anything. If there is no text, reply NOTHING.")

# Asked to reply NOTHING, the model may still say it in a sentence. Only a reply that is all of that counts.
NO_TEXT = re.compile(r"(nothing|there is no (visible |readable |legible )?text( (in|on) (the|this) (image|picture|page))?)[ .!]*", re.I)


def _gemma(picture) -> str | None:
    """The answering model reads the picture. None if it cannot see pictures or Ollama does not answer."""
    model = os.environ.get("GENCANVAS_MODEL", "gemma4-e2b-base")
    try:
        if "vision" not in _ollama("/api/show", {"model": model}).get("capabilities", []):
            return None
        reply = _ollama("/api/chat", {
            "model": model, "stream": False, "think": False, "options": {"temperature": 0},
            "messages": [{"role": "user", "content": ASK, "images": [base64.b64encode(_png(picture)).decode()]}],
        })
    except (OSError, ValueError):
        return None
    text = reply.get("message", {}).get("content", "").strip()
    return "" if NO_TEXT.fullmatch(text) else text


def _rapid(picture) -> str:
    global _reader
    import numpy as np

    if _reader is None:
        import logging

        from rapidocr import RapidOCR

        _reader = RapidOCR()
        logging.getLogger("RapidOCR").setLevel(logging.ERROR)
    result = _reader(np.asarray(picture)[:, :, ::-1])
    if result.boxes is None:
        return ""
    return lines([(float(b[:, 0].min()), float(b[:, 1].min()), float(b[:, 0].max()), float(b[:, 1].max()), text)
                  for b, text, score in zip(result.boxes, result.txts, result.scores) if score >= UNSURE])


def read_image(path: Path) -> str:
    from PIL import Image, ImageOps

    with Image.open(path) as picture:
        return read_picture(ImageOps.exif_transpose(picture))  # phones store a photo sideways and say so


def read_pdf_page(path: Path, number: int) -> str:
    """Page `number`, counted from 1, drawn as a picture and read."""
    import pypdfium2

    doc = pypdfium2.PdfDocument(str(path))
    try:
        page = doc[number - 1]
        width, height = page.get_size()
        return read_picture(page.render(scale=min(200 / 72, SIDE / max(width, height, 1))).to_pil())
    finally:
        doc.close()
