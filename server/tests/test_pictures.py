"""Photos and scans. Each expected word and figure is written on the page here, before the reader sees it.

These run the real picture reader on drawn pages. They say nothing about handwriting: that needs real pages.
"""
from dataclasses import replace
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from gencanvas.api import create_app
from gencanvas.rag_pipeline import ocr
from gencanvas.rag_pipeline.config import Config
from gencanvas.rag_pipeline.embed import HashEmbedder
from gencanvas.rag_pipeline.ocr import lines
from gencanvas.rag_pipeline.parse import parse
from gencanvas.rag_pipeline.service import Service

NOTE = ["Delivery from Bolt arrived late on Tuesday.", "Please pay invoice 4071 before 30 April.", "Oat flour total $600.00"]


def picture(text=NOTE):
    page = Image.new("RGB", (1200, 600), "white")
    draw = ImageDraw.Draw(page)
    for i, line in enumerate(text):
        draw.text((80, 80 + i * 110), line, font=ImageFont.load_default(size=44), fill="black")
    return page


def saved(path, image, **options):
    image.save(path, **options)
    return path


def scanned_pdf(path, *pages):
    """Each page is a picture, or a line of real text."""
    c = canvas.Canvas(str(path), pagesize=(600, 300))
    for page in pages:
        if isinstance(page, str):
            c.drawString(40, 200, page)
        else:
            c.drawImage(ImageReader(page), 0, 0, 600, 300)
        c.showPage()
    c.save()
    return path


def words(blocks):
    return " ".join(" ".join(b.text for b in blocks).split())


@pytest.fixture
def site(tmp_path):
    svc = Service(replace(Config.from_env(), home=tmp_path / "rag"), HashEmbedder())
    return TestClient(create_app(tmp_path / "data", svc, lambda *a: None))


def send(site, path):
    return site.post("/api/documents", files={"file": (path.name, path.read_bytes())})


@pytest.mark.parametrize("name", ["note.png", "note.jpg", "NOTE.JPEG"])
def test_the_words_and_figures_in_a_photo_are_read(tmp_path, name):
    got = words(parse(saved(tmp_path / name, picture())))
    for line in NOTE:
        assert line in got


def test_a_photo_stored_sideways_by_a_phone_is_read_upright(tmp_path):
    turned = picture().rotate(90, expand=True)
    exif = Image.Exif()
    exif[0x0112] = 6  # "turn me a quarter clockwise to see me"
    assert "invoice 4071" in words(parse(saved(tmp_path / "phone.jpg", turned, exif=exif)))


def test_a_scanned_page_is_read_and_keeps_its_page_number(tmp_path):
    blocks = parse(scanned_pdf(tmp_path / "scan.pdf", "The first page has real text on it.", picture()))
    assert [b.page for b in blocks] == [1, 2]
    assert "real text" in blocks[0].text
    assert "invoice 4071" in words(blocks[1:]) and "$600.00" in words(blocks[1:])


def test_an_uploaded_photo_becomes_a_document_that_can_be_searched(site, tmp_path):
    assert send(site, saved(tmp_path / "note.jpg", picture())).status_code == 200
    assert [d["name"] for d in site.get("/api/documents").json()] == ["note.jpg"]


def test_a_photo_with_no_writing_is_refused_not_added_empty(site, tmp_path):
    r = send(site, saved(tmp_path / "empty.png", Image.new("RGB", (800, 600), "white")))
    assert 400 <= r.status_code < 500 and "empty.png" in r.json()["detail"]
    assert site.get("/api/documents").json() == []


def test_a_broken_picture_is_refused_with_its_name(site, tmp_path):
    (tmp_path / "torn.jpg").write_bytes(b"\xff\xd8 not really a picture")
    r = send(site, tmp_path / "torn.jpg")
    assert 400 <= r.status_code < 500 and "torn.jpg" in r.json()["detail"]


def test_words_on_one_line_stay_on_one_line_in_reading_order():
    found = [(400, 102, 480, 130, "48"), (80, 100, 200, 130, "Oat flour"), (80, 180, 190, 210, "Rye flour"), (400, 179, 450, 209, "17")]
    assert lines(found) == "Oat flour  48\nRye flour  17"


def test_every_kind_of_computer_reads_with_gemma(monkeypatch):
    monkeypatch.delenv("GENCANVAS_READER", raising=False)
    for system in ["darwin", "win32", "linux"]:
        monkeypatch.setattr(ocr.sys, "platform", system)
        assert ocr.reader() == "gemma"


def answering(capabilities, said):
    def ollama(path, body):
        if path == "/api/show":
            return {"capabilities": capabilities}
        assert body["messages"][0]["images"], "the picture was not sent"
        return {"message": {"content": said}}

    return ollama


@pytest.mark.parametrize("capabilities, said, expected", [
    (["completion", "vision"], "Pay invoice 4071\n", "Pay invoice 4071"),
    (["completion", "vision"], "NOTHING.", ""),
    (["completion", "vision"], "There is no text in the image.", ""),  # what the real model said of a blank page
    (["completion", "vision"], "There is no text in the contract that covers damp.", "There is no text in the contract that covers damp."),
    (["completion"], "made up", "from the other reader"),  # a model that cannot see is never asked
])
def test_gemma_reads_only_when_it_can_see(monkeypatch, capabilities, said, expected):
    monkeypatch.setenv("GENCANVAS_READER", "gemma")
    monkeypatch.setattr(ocr, "_ollama", answering(capabilities, said))
    other_reader(monkeypatch)
    assert ocr.read_picture(picture()) == expected


def other_reader(monkeypatch):
    for name in ["_apple", "_rapid"]:
        monkeypatch.setattr(ocr, name, lambda picture: "from the other reader")


@pytest.mark.parametrize("system, used", [("darwin", "_apple"), ("win32", "_rapid"), ("linux", "_rapid")])
def test_the_computers_own_reader_is_used_when_ollama_does_not_answer(monkeypatch, system, used):
    def down(path, body):
        raise ConnectionRefusedError

    monkeypatch.setenv("GENCANVAS_READER", "gemma")
    monkeypatch.setattr(ocr.sys, "platform", system)
    monkeypatch.setattr(ocr, "_ollama", down)
    monkeypatch.setattr(ocr, "_apple", lambda picture: "_apple")
    monkeypatch.setattr(ocr, "_rapid", lambda picture: "_rapid")
    assert ocr.read_picture(picture()) == used


@pytest.mark.parametrize("said, seen, expected", [
    ("2023", "", ""),  # what the real model made of a blank page
    ("20n", "", ""),
    ("PAID", "PAID", "PAID"),
    ("one two three four", "", "one two three four"),  # a longer reading stands, the other reader is weak on handwriting
])
def test_a_few_words_count_only_if_there_is_writing_to_see(monkeypatch, said, seen, expected):
    monkeypatch.setenv("GENCANVAS_READER", "gemma")
    monkeypatch.setattr(ocr, "_ollama", answering(["vision"], said))
    for name in ["_apple", "_rapid"]:
        monkeypatch.setattr(ocr, name, lambda picture: seen)
    assert ocr.read_picture(picture()) == expected


@pytest.mark.parametrize("size, colour", [((800, 600), "white"), ((800, 600), "black"), ((800, 600), (200, 180, 150)),
                                          ((1200, 1600), "white"), ((300, 300), "white")])
def test_a_picture_of_nothing_reads_as_nothing(size, colour):
    assert ocr.read_picture(Image.new("RGB", size, colour)) == ""


def test_a_page_with_one_word_is_still_read():
    assert "PAID" in ocr.read_picture(picture(["PAID"])).upper()
