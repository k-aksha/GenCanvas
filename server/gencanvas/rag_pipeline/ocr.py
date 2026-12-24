"""Text in pictures: photos, and PDF pages that are only a picture of a page. Runs on this computer.

RapidOCR is imported only when a picture has to be read. A misread is possible, above all with handwriting,
so the app says which answers came from a picture.
"""
from __future__ import annotations

import threading
from pathlib import Path

IMAGE_EXT = {".jpg", ".jpeg", ".png"}
SIDE = 2400  # longer pictures are shrunk to this many pixels, which keeps memory in hand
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


def read_picture(picture) -> str:
    """The text in a PIL picture. Empty if there is none."""
    global _reader
    import numpy as np

    picture = picture.convert("RGB")
    picture.thumbnail((SIDE, SIDE))
    with _one:  # one picture at a time: each takes all the processor it can get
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
